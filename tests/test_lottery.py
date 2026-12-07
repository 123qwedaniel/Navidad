"""Pruebas del algoritmo del sorteo."""
import random
import secrets
import unittest

from backend import lottery


def people(n, groups=None):
    groups = groups or {}
    return [{"id": i, "name": f"P{i}", "group_id": groups.get(i)} for i in range(1, n + 1)]


class LotteryTests(unittest.TestCase):
    def test_many_random_draws_are_valid(self):
        for n in range(3, 31):
            parts = people(n)
            for _ in range(15):
                result = lottery.draw(parts, [])
                self.assertTrue(lottery.validate_assignment(parts, [], result))

    def test_families_never_give_to_each_other(self):
        groups = {1: "a", 2: "a", 3: "a", 4: "b", 5: "b", 6: None, 7: None, 8: None}
        parts = people(8, groups)
        for _ in range(300):
            result = lottery.draw(parts, [])
            for giver, receiver in result.items():
                if groups.get(giver) is not None:
                    self.assertNotEqual(groups[giver], groups.get(receiver))
            self.assertEqual(sorted(result.values()), list(range(1, 9)))

    def test_individual_exclusions_respected(self):
        parts = people(6)
        exclusions = [(1, 2), (2, 1), (3, 4), (5, 6), (6, 5)]
        for _ in range(300):
            result = lottery.draw(parts, exclusions)
            for pair in exclusions:
                self.assertNotEqual((pair[0], result[pair[0]]), pair)
            self.assertNotIn(1, [result[1]])

    def test_impossible_group_too_big(self):
        # 3 de 5 en la misma familia: solo 2 destinatarios posibles para 3 personas.
        parts = people(5, {1: "a", 2: "a", 3: "a"})
        report = lottery.analyze(parts, [])
        self.assertFalse(report["feasible"])
        self.assertTrue(report["issues"])
        with self.assertRaises(lottery.DrawError):
            lottery.draw(parts, [])

    def test_impossible_when_someone_has_no_options(self):
        parts = people(4)
        exclusions = [(1, 2), (1, 3), (1, 4)]
        report = lottery.analyze(parts, exclusions)
        self.assertFalse(report["feasible"])
        self.assertIn("P1", report["issues"][0])

    def test_impossible_hall_violation_without_obvious_culprit(self):
        # 1,2 solo pueden regalar a 3; 3 y 4 sí tienen opciones y se les puede regalar.
        parts = people(4)
        exclusions = [(1, 2), (1, 4), (2, 1), (2, 4)]
        report = lottery.analyze(parts, exclusions)
        self.assertFalse(report["feasible"])
        self.assertTrue(report["issues"])

    def test_needs_three_participants(self):
        self.assertFalse(lottery.analyze(people(2), [])["feasible"])

    def test_tight_but_possible_is_found(self):
        # Solo existe un ciclo válido: 1->2->3->4->1 (excluimos todo lo demás).
        parts = people(4)
        allowed = {(1, 2), (2, 3), (3, 4), (4, 1)}
        exclusions = [(a, b) for a in range(1, 5) for b in range(1, 5) if a != b and (a, b) not in allowed]
        result = lottery.draw(parts, exclusions)
        self.assertEqual(result, {1: 2, 2: 3, 3: 4, 4: 1})

    def test_stress_random_constraints(self):
        rnd = random.Random(7)
        feasible_count = 0
        for _ in range(200):
            n = rnd.randint(3, 12)
            parts = people(n, {i: rnd.choice([None, "a", "b"]) for i in range(1, n + 1)})
            exclusions = [(rnd.randint(1, n), rnd.randint(1, n)) for _ in range(rnd.randint(0, n))]
            exclusions = [e for e in exclusions if e[0] != e[1]]
            report = lottery.analyze(parts, exclusions)
            if report["feasible"]:
                feasible_count += 1
                result = lottery.draw(parts, exclusions)
                self.assertTrue(lottery.validate_assignment(parts, exclusions, result))
            else:
                with self.assertRaises(lottery.DrawError):
                    lottery.draw(parts, exclusions)
        self.assertGreater(feasible_count, 20)

    def test_validate_detects_bad_assignments(self):
        parts = people(3)
        self.assertFalse(lottery.validate_assignment(parts, [], {1: 1, 2: 3, 3: 2}))   # a sí mismo
        self.assertFalse(lottery.validate_assignment(parts, [], {1: 2, 2: 2, 3: 1}))   # repetido
        self.assertFalse(lottery.validate_assignment(parts, [(1, 2)], {1: 2, 2: 3, 3: 1}))  # exclusión
        self.assertTrue(lottery.validate_assignment(parts, [], {1: 2, 2: 3, 3: 1}))

    def test_results_vary(self):
        parts = people(6)
        results = {tuple(sorted(lottery.draw(parts, []).items())) for _ in range(40)}
        self.assertGreater(len(results), 10)


if __name__ == "__main__":
    unittest.main()
