from django.apps import AppConfig
from django.utils.module_loading import autodiscover_modules


class AccessConfig(AppConfig):
    name = "fortunex.platform.access"
    label = "access"
    verbose_name = "Roles and data scope"

    def ready(self) -> None:
        from fortunex.platform.access import notifications, role_approval
        from fortunex.platform.access.checker import AccessChecker
        from fortunex.platform.access.directory import BusinessTeamDirectory
        from fortunex.shared_kernel.application.authorization import set_permission_checker
        from fortunex.shared_kernel.application.teams import set_team_directory

        autodiscover_modules("permissions")  # every app's permission catalogue
        set_team_directory(BusinessTeamDirectory())
        set_permission_checker(AccessChecker())
        notifications.install()
        role_approval.install()
