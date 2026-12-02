import tempfile
import unittest

from benchmarks.ollama_drc import CASES, check_meaning, create_fixtures


class OllamaBenchmarkTests(unittest.TestCase):
    def test_oracles_cover_vacuity_boundaries_and_column_order(self):
        queries = {
            'actors': '{A | actors(A)}',
            'directed_movies': "{M | exists[D](movies(M,D) and D = 'Kurosawa')}",
            'some': "{A | actors(A) and exists[M](acts(M,A) and movies(M,'Kurosawa'))}",
            'only_including_idle': "{A | actors(A) and not exists[M](acts(M,A) and not movies(M,'Kurosawa'))}",
            'only_with_appearance': "{A | actors(A) and exists[N](acts(N,A)) and not exists[M](acts(M,A) and not movies(M,'Kurosawa'))}",
            'never_acted': '{A | actors(A) and not exists[M](acts(M,A))}',
            'both_directors': "{A | actors(A) and exists[M](acts(M,A) and movies(M,'Kurosawa')) and exists[N](acts(N,A) and movies(N,'Other'))}",
            'every_movie': "{A | actors(A) and not exists[M](movies(M,'Kurosawa') and not acts(M,A))}",
            'apostrophe': "{A | actors(A) and A = 'O''Brien'}",
            'age_range': '{P | exists[A](people(P,A) and A >= 18 and A < 35)}',
            'city_membership': "{P | exists[A,T](people(P,A) and memberships(P,T) and teams(T,'Berlin'))}",
            'every_team': "{P | exists[A](people(P,A)) and not exists[T](teams(T,'Berlin') and not memberships(P,T))}",
            'empty_teams': '{T | exists[C](teams(T,C)) and not exists[P](memberships(P,T))}',
            'two_columns': '{P,A | people(P,A) and A >= 18}',
        }
        with tempfile.TemporaryDirectory() as directory:
            fixtures = create_fixtures(directory)
            for case in CASES:
                with self.subTest(case=case.key):
                    self.assertIsNone(check_meaning(case, queries[case.key], fixtures[case.schema]))

    def test_valid_but_wrong_query_fails_on_counterexample_fixture(self):
        case = next(case for case in CASES if case.key == 'every_movie')
        with tempfile.TemporaryDirectory() as directory:
            fixtures = create_fixtures(directory)
            mismatch = check_meaning(case, '{A | actors(A) and not actors(A)}', fixtures['movies'])
        self.assertEqual(mismatch['fixture'], 1)
        self.assertEqual(mismatch['expected'], [('Ann',)])
        self.assertEqual(mismatch['actual'], [])
