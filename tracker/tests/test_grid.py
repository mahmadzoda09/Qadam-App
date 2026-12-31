import datetime as dt

from django.test import SimpleTestCase

from tracker.services import build_month_grid


class BuildMonthGridTests(SimpleTestCase):
    def assert_grid(self, year, month, days_in_month, extra_days, first_weekday):
        grid = build_month_grid(year, month)
        self.assertEqual(grid["days_in_month"], days_in_month)

        all_days = [d["day"] for b in grid["blocks"] for d in b["days"]]
        self.assertEqual(all_days, list(range(1, days_in_month + 1)))

        titles = [b["title"] for b in grid["blocks"]]
        expected_titles = ["Неделя 1", "Неделя 2", "Неделя 3", "Неделя 4"]
        if extra_days:
            expected_titles.append("Доп")
        self.assertEqual(titles, expected_titles)

        for index, block in enumerate(grid["blocks"][:4]):
            self.assertEqual(
                [d["day"] for d in block["days"]],
                list(range(index * 7 + 1, index * 7 + 8)),
            )
        if extra_days:
            self.assertEqual([d["day"] for d in grid["blocks"][4]["days"]], extra_days)

        self.assertEqual(grid["blocks"][0]["days"][0]["weekday"], first_weekday)
        return grid

    def test_feb_2024_leap_year(self):
        self.assert_grid(2024, 2, 29, [29], "чт")

    def test_feb_2026(self):
        self.assert_grid(2026, 2, 28, [], "вс")

    def test_apr_2026(self):
        self.assert_grid(2026, 4, 30, [29, 30], "ср")

    def test_mar_2026(self):
        self.assert_grid(2026, 3, 31, [29, 30, 31], "вс")

    def test_colours_are_fixed(self):
        grid = build_month_grid(2026, 3)
        self.assertEqual(
            [b["color"] for b in grid["blocks"]],
            ["#3B6FE0", "#5CC97A", "#D45AD4", "#E8A33D", "#8A94A6"],
        )

    def test_weekday_labels_are_sunday_first(self):
        grid = build_month_grid(2026, 3)  # 1 March 2026 is a Sunday
        week1 = grid["blocks"][0]["days"]
        self.assertEqual(
            [d["weekday"] for d in week1], ["вс", "пн", "вт", "ср", "чт", "пт", "сб"]
        )
        self.assertEqual([d["weekday_index"] for d in week1], list(range(7)))
        for block in grid["blocks"]:
            for d in block["days"]:
                self.assertEqual(d["date"], dt.date(2026, 3, d["day"]))

    def test_invalid_month_raises(self):
        with self.assertRaises(ValueError):
            build_month_grid(2026, 13)
        with self.assertRaises(ValueError):
            build_month_grid(2026, 0)
