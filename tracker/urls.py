from django.urls import path

from . import views

app_name = "tracker"

urlpatterns = [
    path("", views.index, name="index"),
    path("today/", views.today_page, name="today"),
    path("month/<int:year>/<int:month>/", views.month_detail, name="month_detail"),
    path("months/", views.month_list, name="month_list"),
    path("month/jump/", views.month_jump, name="month_jump"),
    path("habits/", views.habits_index, name="habits_index"),
    path("habits/<int:year>/<int:month>/", views.habits_page, name="habits"),
    path("habit/<int:habit_id>/", views.habit_page, name="habit_detail"),
    path("reports/", views.reports_index, name="reports_index"),
    path("reports/<int:year>/<int:month>/", views.report_page, name="report"),
    path("reports/<int:year>/<int:month>/csv/", views.report_csv, name="report_csv"),
    path("api/check/toggle/", views.api_toggle, name="api_toggle"),
    path("api/habit/create/", views.api_habit_create, name="api_habit_create"),
    path("api/habit/reorder/", views.api_habit_reorder, name="api_habit_reorder"),
    path("api/habit/<int:habit_id>/update/", views.api_habit_update, name="api_habit_update"),
    path("api/habit/<int:habit_id>/delete/", views.api_habit_delete, name="api_habit_delete"),
    path("api/month/<int:month_id>/copy-habits/", views.api_copy_habits, name="api_copy_habits"),
    path("api/month/<int:month_id>/add-examples/", views.api_add_examples, name="api_add_examples"),
]
