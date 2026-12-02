import tempfile
import unittest

from benchmarks.ollama_drc import (
    ACADEMY_CASES, CASES, EVALUATION_CASES, check_meaning, create_fixtures,
)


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

    def test_academy_oracles_cover_a_new_schema_and_reversed_output_order(self):
        queries = {
            'logic_courses': "{C | courses(C,'Logic')}",
            'logic_students': "{S | exists[L,C](students(S,L) and enrolments(S,C) and courses(C,'Logic'))}",
            'no_logic': "{S | exists[L](students(S,L)) and not exists[C](enrolments(S,C) and courses(C,'Logic'))}",
            'only_logic': "{S | exists[L](students(S,L)) and not exists[C](enrolments(S,C) and not courses(C,'Logic'))}",
            'nonempty_only_logic': "{S | exists[L](students(S,L)) and exists[E](enrolments(S,E)) and not exists[C](enrolments(S,C) and not courses(C,'Logic'))}",
            'every_logic': "{S | exists[L](students(S,L)) and not exists[C](courses(C,'Logic') and not enrolments(S,C))}",
            'level_then_name': '{L,S | students(S,L) and L >= 2 and L <= 4}',
            'logic_or_art': "{S | exists[L,C,T](students(S,L) and enrolments(S,C) and courses(C,T) and (T='Logic' or T='Art'))}",
            'unattended_courses': '{C | exists[T](courses(C,T)) and not exists[S](enrolments(S,C))}',
            'student_apostrophe': "{S | exists[L](students(S,L)) and S = 'N''Goma'}",
        }
        with tempfile.TemporaryDirectory() as directory:
            fixtures = create_fixtures(directory)
            for case in ACADEMY_CASES:
                with self.subTest(case=case.key):
                    self.assertIsNone(check_meaning(case, queries[case.key], fixtures['academy']))

    def test_supply_oracles_cover_different_argument_positions_and_numeric_keys(self):
        queries = {
            'region_then_code': "{R,S | suppliers(S,R) and R='North'}",
            'some_bolts': "{S | exists[R](suppliers(S,R)) and exists[P](deliveries(P,S) and parts('bolt',P))}",
            'no_bolts': "{S | exists[R](suppliers(S,R)) and not exists[P](deliveries(P,S) and parts('bolt',P))}",
            'only_bolts': "{S | exists[R](suppliers(S,R)) and not exists[P](deliveries(P,S) and not parts('bolt',P))}",
            'nonempty_only_bolts': "{S | exists[R](suppliers(S,R)) and exists[D](deliveries(D,S)) and not exists[P](deliveries(P,S) and not parts('bolt',P))}",
            'every_bolt': "{S | exists[R](suppliers(S,R)) and not exists[P](parts('bolt',P) and not deliveries(P,S))}",
            'undelivered_parts': '{P | exists[K](parts(K,P)) and not exists[S](deliveries(P,S))}',
            'quoted_region': "{S | suppliers(S,'L''Ouest')}",
        }
        with tempfile.TemporaryDirectory() as directory:
            fixtures = create_fixtures(directory)
            for case in EVALUATION_CASES:
                with self.subTest(case=case.key):
                    self.assertIsNone(check_meaning(case, queries[case.key], fixtures['supply']))
