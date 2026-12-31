from django.contrib import admin

from .models import Check, Habit, Month


class HabitInline(admin.TabularInline):
    model = Habit
    extra = 0
    fields = ("order", "emoji", "name")


@admin.register(Month)
class MonthAdmin(admin.ModelAdmin):
    list_display = ("user", "year", "month", "title", "created_at")
    list_filter = ("year", "month", "user")
    search_fields = ("user__username", "title")
    list_select_related = ("user",)
    inlines = [HabitInline]


@admin.register(Habit)
class HabitAdmin(admin.ModelAdmin):
    list_display = ("name", "emoji", "month", "order", "created_at")
    list_filter = ("month__year", "month__month", "month__user")
    search_fields = ("name", "month__user__username")
    list_select_related = ("month", "month__user")


@admin.register(Check)
class CheckAdmin(admin.ModelAdmin):
    list_display = ("habit", "date", "done")
    list_filter = ("done", "date", "habit__month__user")
    search_fields = ("habit__name",)
    date_hierarchy = "date"
    list_select_related = ("habit", "habit__month", "habit__month__user")
