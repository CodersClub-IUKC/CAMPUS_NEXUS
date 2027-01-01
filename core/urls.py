"""
URL configuration for core project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from core.settings import common
from django.views.generic import RedirectView
from core import views as core_views

from campus_nexus import admin_views as campus_admin_views

urlpatterns = [
    path("", RedirectView.as_view(pattern_name="staff:app", permanent=False), name="home"),
    path("manifest.webmanifest", core_views.webmanifest, name="webmanifest"),
    path("service-worker.js", core_views.service_worker, name="service_worker"),
    path("offline/", core_views.offline, name="offline"),
    path("api/health/", core_views.health, name="health"),
    path(
        "favicon.ico",
        RedirectView.as_view(url="/static/img/favicon.ico", permanent=True),
        name="favicon",
    ),
    # Passwords are handled in the staff app. These addresses are in emails and bookmarks.
    path("admin/password_reset/", RedirectView.as_view(url="/staff/forgot-password"), name="admin_password_reset"),
    path(
        "reset/<uidb64>/<token>/",
        RedirectView.as_view(url="/staff/reset-password/%(uidb64)s/%(token)s"),
        name="password_reset_confirm",
    ),
    path("admin/logout/", auth_views.LogoutView.as_view(next_page="staff:app")),
    path('admin/campus_nexus/billing-dashboard/', campus_admin_views.billing_dashboard, name='billing_dashboard'),
    path('admin/', admin.site.urls),
    path("", include("campus_nexus.staff.urls")),
    path("api/v1/", include("campus_nexus.api.v1.urls")),
    path("api/v2/campus_nexus/", include('campus_nexus.urls')),
]

if settings.DEBUG:
    import debug_toolbar
    urlpatterns = [
        path('__debug__/', include(debug_toolbar.urls)),
    ] + urlpatterns

urlpatterns += static(common.MEDIA_URL, document_root=common.MEDIA_ROOT)
