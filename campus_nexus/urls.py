from django.urls import path

from campus_nexus.views import github_deploy

urlpatterns = [
    path("deploy/", github_deploy, name="github_deploy"),
]
