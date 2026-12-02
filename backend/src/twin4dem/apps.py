from django.contrib.admin.apps import AdminConfig


class Twin4DemAdminConfig(AdminConfig):
    """Install the project's admin site in place of the stock one.

    The site class is named by dotted path rather than imported, because the
    site module queries the models and must be imported only after the
    application registry is ready. It is resolved on the first access to
    ``admin.site``, which the admin app performs during autodiscovery.
    """

    default_site = "twin4dem.admin.Twin4DemAdminSite"
