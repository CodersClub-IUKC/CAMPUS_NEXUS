from django.urls import path, re_path

from . import accounts, api, app, pages, sections

app_name = "staff"

urlpatterns = [
    path("api/staff/v1/sign-in/", accounts.sign_in, name="sign_in"),
    path("api/staff/v1/sign-out/", accounts.sign_out, name="sign_out"),
    path("api/staff/v1/password/", accounts.change_password, name="change_password"),
    path("api/staff/v1/password/forgot/", accounts.ForgotPasswordView.as_view(), name="forgot_password"),
    path("api/staff/v1/password/reset/<str:uid>/<str:token>/", accounts.ResetPasswordView.as_view(), name="reset_password"),
    path("api/staff/v1/session/", api.SessionView.as_view(), name="session"),
    path("api/staff/v1/dashboard/", api.DashboardView.as_view(), name="dashboard"),
    path("api/staff/v1/search/", api.SearchView.as_view(), name="search"),
    path("api/staff/v1/open-charges/", api.OpenChargesView.as_view(), name="open_charges"),
    path("api/staff/v1/payments/", api.RecordPaymentView.as_view(), name="record_payment"),
    path("api/staff/v1/announcements/", api.DraftAnnouncementView.as_view(), name="draft_announcement"),
    path("api/staff/v1/attention/", pages.attention, name="attention"),
    path("api/staff/v1/calendar/", pages.calendar, name="calendar"),
    path("api/staff/v1/billing/", pages.billing, name="billing"),
    path("api/staff/v1/reminders/", pages.send_reminders, name="reminders"),
    path("api/staff/v1/problem/", pages.report_problem, name="report_problem"),
    path("api/staff/v1/imports/", pages.modules, name="modules"),
    path("api/staff/v1/imports/<slug:key>/", pages.import_file, name="import_file"),
    path("api/staff/v1/imports/<slug:key>/confirm/", pages.confirm_import, name="confirm_import"),
    path("api/staff/v1/imports/<slug:key>/file/<slug:kind>/", pages.download_rows, name="download_rows"),
    path("api/staff/v1/imports/<slug:key>/template/<slug:kind>/", pages.download_template, name="download_template"),
    path("api/staff/v1/permissions/", pages.permissions, name="permissions"),
    path("api/staff/v1/sections/bill/<int:pk>/members/", sections.bill_members, name="bill_members"),
    path("api/staff/v1/sections/user/<int:pk>/password/", sections.set_password, name="set_password"),
    path("api/staff/v1/sections/<slug:name>/", sections.section_list, name="section"),
    path("api/staff/v1/sections/<slug:name>/action/", sections.section_action, name="section_action"),
    path("api/staff/v1/sections/<slug:name>/choices/", sections.section_choices, name="section_choices"),
    path("api/staff/v1/sections/<slug:name>/new/", sections.section_form, name="section_new"),
    path("api/staff/v1/sections/<slug:name>/<int:pk>/", sections.section_form, name="section_record"),
    path("api/staff/v1/sections/<slug:name>/<int:pk>/delete/", sections.section_delete, name="section_delete"),
    path("api/staff/v1/sections/<slug:name>/<int:pk>/tools/<slug:tool>/", sections.record_tool, name="record_tool"),
    path("staff/", app.staff_app, name="app"),
    re_path(r"^staff/(?P<page>.+)$", app.staff_app, name="app_page"),
]
