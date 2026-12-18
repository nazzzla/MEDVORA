"""Production safety for demo seeding (flask seed / seed --force / reset-demo / settings page)."""
import sys, os

import pytest
from sqlalchemy import inspect

from inventory import create_app
from inventory.extensions import db
from inventory.models import Role, User

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import seed as seed_mod  # noqa: E402


def _make(env, tmp_path, monkeypatch, demo="1"):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/{env}.db")
    monkeypatch.setenv("SECRET_KEY", "k" * 40)
    monkeypatch.setenv("MEDVORA_DEMO_MODE", demo)
    from config import CONFIGS
    for cfg in CONFIGS.values():      # config classes read env at import time; re-point them for this test
        cfg.SQLALCHEMY_DATABASE_URI = f"sqlite:///{tmp_path}/{env}.db"
    app = create_app(env)
    app.config["DEMO_MODE"] = demo == "1"
    return app


@pytest.fixture(autouse=True)
def _restore_config():
    from config import CONFIGS
    saved = {k: v.SQLALCHEMY_DATABASE_URI for k, v in CONFIGS.items()}
    yield
    for k, v in CONFIGS.items():
        v.SQLALCHEMY_DATABASE_URI = saved[k]


def _prod_db_with_real_data(app):
    """A 'production' database that already holds real data (one role + one admin user)."""
    with app.app_context():
        db.create_all()
        r = Role(key="admin", name="Administrator", description="real")
        db.session.add(r)
        db.session.flush()
        u = User(username="realadmin", email="real@hospital.test", full_name="Real Admin", role_id=r.id)
        u.set_password("not-a-demo-password-1!")
        db.session.add(u)
        db.session.commit()


@pytest.mark.parametrize("args", [["seed"], ["seed", "--force"], ["reset-demo"]])
@pytest.mark.parametrize("demo", ["0", "1"])
def test_production_never_seeds_or_drops(tmp_path, monkeypatch, args, demo):
    app = _make("production", tmp_path, monkeypatch, demo)
    _prod_db_with_real_data(app)
    res = app.test_cli_runner().invoke(args=args)
    assert res.exit_code != 0, res.output
    with app.app_context():
        assert "users" in inspect(db.engine).get_table_names()          # tables not dropped
        assert [u.username for u in User.query.all()] == ["realadmin"]  # data untouched, no demo accounts added
        assert Role.query.count() == 1


def test_production_seed_into_empty_db_is_also_refused(tmp_path, monkeypatch):
    app = _make("production", tmp_path, monkeypatch, "1")
    with app.app_context():
        db.create_all()
    assert app.test_cli_runner().invoke(args=["seed"]).exit_code != 0
    with app.app_context():
        assert User.query.count() == 0


def test_run_seed_guard_is_the_choke_point(tmp_path, monkeypatch):
    """Even calling run_seed() directly (e.g. `python seed.py`, settings page) is refused in production."""
    app = _make("production", tmp_path, monkeypatch, "1")
    _prod_db_with_real_data(app)
    with app.app_context():
        with pytest.raises(seed_mod.SeedNotAllowed):
            seed_mod.run_seed(force=True)
        with pytest.raises(seed_mod.SeedNotAllowed):
            seed_mod.run_seed()
        assert User.query.count() == 1


def test_force_requires_demo_mode_even_outside_production(tmp_path, monkeypatch):
    app = _make("development", tmp_path, monkeypatch, "0")
    _prod_db_with_real_data(app)
    res = app.test_cli_runner().invoke(args=["seed", "--force"])
    assert res.exit_code != 0
    with app.app_context():
        assert [u.username for u in User.query.all()] == ["realadmin"]


def test_settings_page_reset_demo_blocked_in_production(tmp_path, monkeypatch):
    app = _make("production", tmp_path, monkeypatch, "1")
    app.config["WTF_CSRF_ENABLED"] = False
    _prod_db_with_real_data(app)
    with app.app_context():
        u = User.query.one()
        u.role.key = "admin"
        db.session.commit()
    c = app.test_client()
    # log in as the real admin (password hashing is real here, only one login)
    r = c.post("/inventory/login", data={"identity": "realadmin", "password": "not-a-demo-password-1!"}, base_url="https://localhost")
    assert r.status_code == 302
    c.post("/inventory/settings/action", data={"action": "reset_demo"}, base_url="https://localhost")
    with app.app_context():
        assert [u.username for u in User.query.all()] == ["realadmin"]


def _light_seed(monkeypatch):
    """Run the real master-data build but skip the ~50 s transaction simulation."""
    for name in ("simulate", "build_requests", "build_procurement_extras", "build_returns_and_expiry", "adjust_scenarios", "build_current_opnames"):
        monkeypatch.setattr(seed_mod, name, lambda c: None)


def test_development_seed_and_reset_demo_still_work(tmp_path, monkeypatch):
    _light_seed(monkeypatch)
    app = _make("development", tmp_path, monkeypatch, "1")
    runner = app.test_cli_runner()
    with app.app_context():
        db.create_all()
    assert runner.invoke(args=["seed"]).exit_code == 0
    with app.app_context():
        assert User.query.count() == 10 and Role.query.count() == 6
        db.session.add(Role(key="marker", name="Marker", description="x"))
        db.session.commit()
    # plain seed on a non-empty DB must not wipe anything
    assert runner.invoke(args=["seed"]).exit_code == 0
    with app.app_context():
        assert Role.query.filter_by(key="marker").count() == 1
    # reset-demo / --force rebuild from scratch (marker disappears)
    assert runner.invoke(args=["reset-demo"]).exit_code == 0
    with app.app_context():
        assert Role.query.filter_by(key="marker").count() == 0 and User.query.count() == 10


# ---------------------------------------------------------------- direct `python seed.py` (subprocess)
import sqlite3  # noqa: E402
import subprocess  # noqa: E402


def _make_prod_like_db(path):
    """Temporary SQLite file with an existing table and a real user. NEVER a real production DB."""
    con = sqlite3.connect(path)
    con.execute("create table roles (id integer primary key, key text, name text, description text)")
    con.execute("create table users (id integer primary key, username text)")
    con.execute("insert into roles values (1,'admin','Administrator','real')")
    con.execute("insert into users values (1,'realadmin')")
    con.commit()
    con.close()


def _run_seed_py(tmp_path, **env_over):
    db = tmp_path / "prodlike.db"
    _make_prod_like_db(db)
    env = {k: v for k, v in os.environ.items() if k not in ("FLASK_ENV", "SECRET_KEY", "MEDVORA_DEMO_MODE", "DATABASE_URL")}
    env.update(SECRET_KEY="test-secret-" + "x" * 30, MEDVORA_DEMO_MODE="1", DATABASE_URL=f"sqlite:///{db}")
    env.update(env_over)
    # run from the temp dir so no .env of the project directory is picked up by accident
    r = subprocess.run([sys.executable, os.path.join(ROOT, "seed.py")], cwd=str(tmp_path), env={**env, "PYTHONPATH": ROOT},
                       capture_output=True, text=True, timeout=120)
    con = sqlite3.connect(db)
    state = dict(tables=sorted(t for (t,) in con.execute("select name from sqlite_master where type='table'")),
                 users=con.execute("select username from users").fetchall(), roles=con.execute("select count(*) from roles").fetchone()[0])
    con.close()
    return r, state


def _assert_untouched(r, state):
    assert r.returncode != 0, r.stdout + r.stderr
    assert state["tables"] == ["roles", "users"]        # no drop_all, no create_all of the demo schema
    assert state["users"] == [("realadmin",)]           # existing user intact, no demo accounts
    assert state["roles"] == 1
    assert "Traceback" not in r.stderr and "DITOLAK" in r.stderr   # clean refusal, not a raw traceback


def test_direct_python_seed_refused_in_production(tmp_path):
    r, state = _run_seed_py(tmp_path, FLASK_ENV="production")
    _assert_untouched(r, state)
    assert "produksi" in r.stderr


def test_direct_python_seed_production_selected_from_dotenv(tmp_path):
    """FLASK_ENV supplied only through a .env file must still select production (dotenv loaded first).

    The project is copied to a temp dir so a throw-away .env can sit next to seed.py without touching the real project's .env.
    """
    import shutil
    proj = tmp_path / "proj"
    shutil.copytree(ROOT, proj, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "instance", ".git", ".env", "*.db", "tests"))
    (proj / ".env").write_text("FLASK_ENV=production\n")
    db = tmp_path / "prodlike.db"
    _make_prod_like_db(db)
    env = {k: v for k, v in os.environ.items() if k not in ("FLASK_ENV", "SECRET_KEY", "MEDVORA_DEMO_MODE", "DATABASE_URL")}
    env.update(SECRET_KEY="test-secret-" + "x" * 30, MEDVORA_DEMO_MODE="1", DATABASE_URL=f"sqlite:///{db}")   # FLASK_ENV only in .env
    r = subprocess.run([sys.executable, str(proj / "seed.py")], cwd=str(proj), env=env, capture_output=True, text=True, timeout=120)
    con = sqlite3.connect(db)
    state = dict(tables=sorted(t for (t,) in con.execute("select name from sqlite_master where type='table'")),
                 users=con.execute("select username from users").fetchall(), roles=con.execute("select count(*) from roles").fetchone()[0])
    con.close()
    _assert_untouched(r, state)


def test_direct_python_seed_unknown_env_is_refused_not_downgraded(tmp_path):
    r, state = _run_seed_py(tmp_path, FLASK_ENV="prod")       # typo must not silently become "development"
    _assert_untouched(r, state)


def test_direct_python_seed_production_without_secret_key_is_clean_refusal(tmp_path):
    r, state = _run_seed_py(tmp_path, FLASK_ENV="production", SECRET_KEY="")
    _assert_untouched(r, state)


# ---------------------------------------------------------------- invalid environment names must never become "development"
import shutil  # noqa: E402

import config as config_mod  # noqa: E402


@pytest.fixture(scope="module")
def proj_copy(tmp_path_factory):
    """Throw-away copy of the project (no .env, no instance/db) so CLI subprocesses never touch the real project files."""
    proj = tmp_path_factory.mktemp("projcopy") / "proj"
    shutil.copytree(ROOT, proj, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache", "instance", ".git", ".env", "*.db", "tests"))
    return proj


def _flask_cli(proj, tmp_path, args, **env_over):
    db = tmp_path / "prodlike.db"
    if db.exists():
        db.unlink()
    _make_prod_like_db(db)
    env = {k: v for k, v in os.environ.items() if k not in ("FLASK_ENV", "SECRET_KEY", "MEDVORA_DEMO_MODE", "DATABASE_URL")}
    env.update(SECRET_KEY="test-secret-" + "x" * 30, MEDVORA_DEMO_MODE="1", DATABASE_URL=f"sqlite:///{db}")
    env.update(env_over)
    r = subprocess.run([sys.executable, "-m", "flask", "--app", "app", *args], cwd=str(proj), env=env, capture_output=True, text=True, timeout=120)
    con = sqlite3.connect(db)
    state = dict(tables=sorted(t for (t,) in con.execute("select name from sqlite_master where type='table'")),
                 users=con.execute("select username from users").fetchall(), roles=con.execute("select count(*) from roles").fetchone()[0])
    con.close()
    return r, state


@pytest.mark.parametrize("bad", ["prod", "staging", "Production", "developmnet", ""])
def test_flask_cli_seed_force_with_invalid_env_fails_safely(proj_copy, tmp_path, bad):
    r, state = _flask_cli(proj_copy, tmp_path, ["seed", "--force"], FLASK_ENV=bad)
    assert r.returncode != 0, r.stdout + r.stderr
    assert state["tables"] == ["roles", "users"] and state["users"] == [("realadmin",)] and state["roles"] == 1
    assert "Traceback" not in r.stderr
    assert f"Environment '{bad}' tidak dikenal" in r.stderr and "development, production, testing" in r.stderr


def test_flask_cli_production_seed_force_refused(proj_copy, tmp_path):
    r, state = _flask_cli(proj_copy, tmp_path, ["seed", "--force"], FLASK_ENV="production")
    assert r.returncode != 0 and "produksi" in r.stderr
    assert state["tables"] == ["roles", "users"] and state["users"] == [("realadmin",)]


@pytest.mark.parametrize("bad", ["prod", "staging", ""])
def test_direct_python_seed_invalid_env_names_the_problem(tmp_path, bad):
    r, state = _run_seed_py(tmp_path, FLASK_ENV=bad)
    _assert_untouched(r, state)
    assert f"Environment '{bad}' tidak dikenal" in r.stderr


def test_app_py_import_with_invalid_env_exits_cleanly(proj_copy, tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "FLASK_ENV"}
    env["FLASK_ENV"] = "prod"
    r = subprocess.run([sys.executable, "-c", "import app"], cwd=str(proj_copy), env=env, capture_output=True, text=True, timeout=60)
    assert r.returncode != 0 and "tidak dikenal" in r.stderr and "Traceback" not in r.stderr


# valid configurations keep working
def test_resolve_config_rules(monkeypatch):
    monkeypatch.delenv("FLASK_ENV", raising=False)
    assert config_mod.resolve_config()[0] == "development"          # default only when FLASK_ENV is not set at all
    for name in ("development", "testing", "production"):
        assert config_mod.resolve_config(name)[0] == name
        monkeypatch.setenv("FLASK_ENV", name)
        assert config_mod.resolve_config()[0] == name
    for bad in ("prod", "staging", "Production", " production", "", "dev"):
        with pytest.raises(config_mod.ConfigError):
            config_mod.resolve_config(bad)
        monkeypatch.setenv("FLASK_ENV", bad)
        with pytest.raises(config_mod.ConfigError):
            config_mod.resolve_config()


def test_create_app_rejects_unknown_and_accepts_valid(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/v.db")
    monkeypatch.setenv("SECRET_KEY", "k" * 40)
    for bad in ("prod", "staging", "", "Development"):
        with pytest.raises(config_mod.ConfigError):
            create_app(bad)
    monkeypatch.setenv("FLASK_ENV", "prod")
    with pytest.raises(config_mod.ConfigError):
        create_app()                                              # env-driven path is strict too
    monkeypatch.delenv("FLASK_ENV")
    assert create_app().config["ENV_NAME"] == "development"
    assert create_app("testing").config["ENV_NAME"] == "testing"
    assert create_app("production").config["ENV_NAME"] == "production"
    monkeypatch.setenv("FLASK_ENV", "production")
    assert create_app().config["ENV_NAME"] == "production"


def test_flask_cli_valid_environments_still_work(proj_copy, tmp_path):
    for env in ("development", "testing", "production"):
        r, _ = _flask_cli(proj_copy, tmp_path, ["routes"], FLASK_ENV=env)
        assert r.returncode == 0 and "/inventory/login" in r.stdout, (env, r.stderr)
    r, _ = _flask_cli(proj_copy, tmp_path, ["routes"])   # FLASK_ENV unset -> development default
    assert r.returncode == 0
