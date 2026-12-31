"""Create the demo user with example habits and random checks."""
import random

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from tracker import services
from tracker.models import Check, Habit


class Command(BaseCommand):
    help = "Create user demo/demo12345 with example habits and random checks for this month."

    def handle(self, *args, **options):
        today = timezone.localdate()
        with transaction.atomic():
            user, created = User.objects.get_or_create(username="demo")
            user.set_password("demo12345")
            user.save()

            month = services.get_or_create_month(user, today.year, today.month)
            services.add_example_habits(user, month.id)

            habits = list(Habit.objects.filter(month=month))
            Check.objects.filter(habit__in=habits).delete()
            first, _ = services.month_bounds(today.year, today.month)
            checks = []
            for habit in habits:
                chance = random.uniform(0.45, 0.95)
                for day_number in range(1, today.day + 1):
                    if random.random() < chance:
                        checks.append(
                            Check(habit=habit, date=first.replace(day=day_number), done=True)
                        )
            Check.objects.bulk_create(checks)

        verb = "Created" if created else "Updated"
        self.stdout.write(self.style.SUCCESS(
            f"{verb} user demo / demo12345: {len(habits)} habits, {len(checks)} checks "
            f"for {services.month_label(today.year, today.month)}."
        ))
