from .app import SERVICE_SPEC, create_hr_app

app = create_hr_app()

__all__ = ("SERVICE_SPEC", "app", "create_hr_app")
