"""Independent schedule oracle regressions using ordinary synthetic observations."""

import unittest

from scripts.ehci_native import verify_timing


class TimingTests(unittest.TestCase):
    duration = 2000
    admit = 10000
    deadline = admit + duration

    def observations(self, case, **updates):
        end = self.deadline
        values = dict(
            admit=self.admit,
            start=1000,
            verify=0,
            ready=self.admit,
            delivered=end + 1,
            clean=0,
            ack=end,
            rc=-1,
            published=0,
            replies=1,
            wakes=1,
            drops=0,
            stale=0,
        )
        values.update(updates)
        counter = (values["start"] + values["ack"] * 243 // 128 - self.admit * 243 // 128) % 2**32
        rows = [
            "HELD_PROGRESS control bulk sd watchdog".split(),
            ["TIMING", *map(str, values.values())],
            ["RESULT_COUNTER", str(values["ack"]), str(counter)],
            ["LOAN_BYTES", "57", "57", str(values["published"])],
            ["ACK_RETURN", "-1" if case == "read-ack" else "0"],
        ]
        if values["ready"]:
            rows.append(["WORK_STATUS", "-1" if case == "prepare-wrap" else "0"])
        return rows

    def check(self, case, rows):
        return verify_timing(case, rows, self.duration)

    def test_plan_deadline_rejects_an_entire_counter_revolution(self):
        rows = self.observations("prepare-wrap", start=2**32 - 100, ack=self.admit + 2**32)
        with self.assertRaises(ValueError):
            self.check("prepare-wrap", rows)
        rows = self.observations("prepare-wrap", start=2**32 - 100)
        self.assertEqual(self.check("prepare-wrap", rows)["deadline_us"], self.deadline)

    def test_wrap_requires_actual_counter_progress_at_the_budget(self):
        case = "prepare-wrap"
        start = 2**32 - 100
        rows = self.observations(case, start=start)
        for timestamp, ticks in (
            (self.deadline, start),  # A stuck counter despite the fired alarm.
            (self.deadline, int(rows[2][2]) + 1),
            (
                self.deadline - 1,
                (start + (self.deadline - 1) * 243 // 128 - self.admit * 243 // 128) % 2**32,
            ),
        ):
            rows[2] = ["RESULT_COUNTER", str(timestamp), str(ticks)]
            with self.subTest(timestamp=timestamp, ticks=ticks), self.assertRaises(ValueError):
                self.check(case, rows)

    def test_idle_deadline_uses_only_observed_timer_and_classifies_lateness(self):
        rows = self.observations("prepare-stuck", ready=0, delivered=0)
        self.assertEqual(self.check("prepare-stuck", rows)["deadline_miss_us"], 0)
        late = self.observations("prepare-stuck", ready=0, delivered=0, ack=self.deadline + 2)
        self.assertEqual(self.check("prepare-stuck", late)["deadline_miss_us"], 2)
        rows[1][11] = "0"
        with self.assertRaises(ValueError):
            self.check("prepare-stuck", rows)

    def test_late_comparison_and_delayed_result_are_distinct(self):
        t = self.deadline + 1
        comparison = self.observations("prepare-late", verify=t, ready=t, delivered=t)
        self.check("prepare-late", comparison)
        with self.assertRaises(ValueError):
            self.check("prepare-delayed", comparison)
        delivery = self.observations("prepare-delayed")
        self.check("prepare-delayed", delivery)
        with self.assertRaises(ValueError):
            self.check("prepare-late", delivery)

    def test_idle_completion_needs_only_the_actual_worker_notification(self):
        case, t = "read-idle", self.deadline - 100
        rows = self.observations(case, ready=t, delivered=t, clean=t, ack=t, rc=0, published=1)
        rows.append(["IDLE_COMPLETION", str(t), str(t), str(t), "1"])
        self.assertTrue(self.check(case, rows)["published"])
        for i, value in ((1, 0), (2, 0), (2, t - 1), (3, 0), (4, 2)):
            bad = [r.copy() for r in rows]
            bad[-1][i] = str(value)
            with self.subTest(i=i, value=value), self.assertRaises(ValueError):
                self.check(case, bad)
        with self.assertRaises(ValueError):
            self.check(case, rows[:-1])

    def test_neighbouring_completion_edges(self):
        for delta, case in ((-1, "read-before"), (0, "read-at"), (1, "read-after")):
            t = self.deadline + delta
            args = dict(ready=t, delivered=t)
            if delta < 0:
                args.update(clean=t, ack=t, rc=0, published=1)
            self.check(case, self.observations(case, **args))
            with self.subTest(case=case), self.assertRaises(ValueError):
                self.check(case, self.observations(case, **dict(args, ready=t - 1)))
        with self.assertRaises(ValueError):
            self.check("read-at", self.observations("read-at", clean=self.deadline))

    def test_spanning_bulk_accepts_independently_observed_ack_and_reports_its_lateness(self):
        case = "read-controller-span"
        entered, left = self.admit + 1, self.deadline + 100
        interval = ["BULK_INTERVAL", str(entered), str(left)]
        for lag in (0, 50, 100, 101):
            ack = self.deadline + lag
            rows = self.observations(case, ack=ack, delivered=self.deadline, wakes=0)
            outcome = self.check(case, [*rows, interval])
            self.assertEqual(outcome["deadline_miss_us"], lag)
            self.assertEqual(outcome["acknowledged_us"], ack)
            self.assertEqual(outcome["ipc_reply_result"], -1)
            self.assertEqual(outcome["acknowledgement_syscall_result"], 0)
            self.assertEqual(
                (outcome["controller_start_us"], outcome["controller_finish_us"]), (entered, left)
            )
            self.assertFalse(outcome["published"])
        for updates in ({"ack": self.deadline - 1}, {"rc": 0}, {"published": 1}):
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                self.check(
                    case, [*self.observations(case, delivered=self.deadline, **updates), interval]
                )
        for begin, end in ((self.deadline, left), (entered, self.deadline)):
            with self.subTest(begin=begin, end=end), self.assertRaises(ValueError):
                self.check(case, [*rows, ["BULK_INTERVAL", str(begin), str(end)]])
        rows[4] = ["ACK_RETURN", "-1"]
        with self.assertRaisesRegex(ValueError, "ACK syscall"):
            self.check(case, [*rows, interval])

    def test_saturated_queue_requires_real_batch_and_dropped_alarm(self):
        case = "read-saturated"
        rows = self.observations(case, drops=2, wakes=0)
        rows.append(["SATURATED", "32"])
        self.check(case, rows)
        for index, value in ((1, "0"), (-1, "31")):
            bad = [r.copy() for r in rows]
            bad[index][-2 if index == 1 else -1] = value
            with self.assertRaises(ValueError):
                self.check(case, bad)

    def test_only_an_observed_earlier_alarm_can_witness_rearming(self):
        case, t = "read-rearm", self.deadline - 1
        rows = self.observations(case, delivered=t, clean=t, ack=t, rc=0, published=1, stale=1)
        rows.append(["REARM", "9000", "10000", "10000", "10000"])
        self.check(case, rows)
        rows[-1][1] = "11000"
        with self.assertRaises(ValueError):
            self.check(case, rows)
