"""Data model: a user's Month holds ordered Habits, each with daily Checks."""
from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models


class Month(models.Model):
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="months"
    )
    year = models.PositiveIntegerField()
    month = models.PositiveSmallIntegerField(
        validators=[MinValueValidator(1), MaxValueValidator(12)]
    )
    title = models.CharField(max_length=120, default="Месяц")
    # False until the month has been offered the habits of an earlier month
    # (see services.get_or_create_month). Once True, an emptied month stays empty.
    carry_checked = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = ("user", "year", "month")
        ordering = ["-year", "-month"]
        verbose_name = "месяц"
        verbose_name_plural = "месяцы"

    def __str__(self):
        return f"{self.user} · {self.year}-{self.month:02d}"


class Habit(models.Model):
    DAILY = "daily"
    WEEKDAYS = "weekdays"
    WEEKLY = "weekly"
    SCHEDULE_CHOICES = [
        (DAILY, "Каждый день"),
        (WEEKDAYS, "По дням недели"),
        (WEEKLY, "N раз в неделю"),
    ]
    ALL_WEEKDAYS = 0b1111111  # bit 0 = вс … bit 6 = сб (Sunday-first, like the grid)

    month = models.ForeignKey(Month, on_delete=models.CASCADE, related_name="habits")
    emoji = models.CharField(max_length=8, blank=True, default="")
    name = models.CharField(max_length=120)
    order = models.PositiveIntegerField(default=0)
    schedule = models.CharField(max_length=10, choices=SCHEDULE_CHOICES, default=DAILY)
    weekdays = models.PositiveSmallIntegerField(
        default=ALL_WEEKDAYS, validators=[MinValueValidator(1), MaxValueValidator(ALL_WEEKDAYS)]
    )
    per_week = models.PositiveSmallIntegerField(
        default=3, validators=[MinValueValidator(1), MaxValueValidator(7)]
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]
        verbose_name = "привычка"
        verbose_name_plural = "привычки"

    def __str__(self):
        return f"{self.emoji} {self.name}".strip()


class Check(models.Model):
    habit = models.ForeignKey(Habit, on_delete=models.CASCADE, related_name="checks")
    date = models.DateField()
    done = models.BooleanField(default=True)
    # An excused day (illness, trip): it is left out of percentages and does not break streaks.
    skipped = models.BooleanField(default=False)

    class Meta:
        unique_together = ("habit", "date")
        indexes = [models.Index(fields=["habit", "date"], name="check_habit_date_idx")]
        ordering = ["date"]
        verbose_name = "отметка"
        verbose_name_plural = "отметки"

    def __str__(self):
        mark = "✓" if self.done else ("–" if self.skipped else "✗")
        return f"{self.habit} · {self.date:%Y-%m-%d} · {mark}"
