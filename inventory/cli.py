"""Flask CLI helpers:  flask init-db | flask seed | flask reset-demo"""
import click

from .extensions import db


def register_cli(app):
    @app.cli.command("init-db")
    def init_db():
        """Create all tables."""
        db.create_all()
        click.echo("Tabel database dibuat.")

    @app.cli.command("seed")
    @click.option("--force", is_flag=True, help="Hapus data lama lalu isi ulang.")
    def seed_cmd(force):
        """Isi database dengan data demo yang konsisten."""
        from seed import SeedNotAllowed, run_seed
        try:
            run_seed(force=force)
        except SeedNotAllowed as e:
            raise click.ClickException(str(e))

    @app.cli.command("reset-demo")
    def reset_demo():
        """(Development only) hapus & isi ulang data demo."""
        if not app.config.get("DEMO_MODE") or app.config.get("ENV_NAME") == "production":
            raise click.ClickException("reset-demo hanya tersedia pada mode pengembangan/demo.")
        from seed import SeedNotAllowed, run_seed
        try:
            run_seed(force=True)
        except SeedNotAllowed as e:
            raise click.ClickException(str(e))
