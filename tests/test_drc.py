import tempfile
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from DRC.DRC import process_drc_query, semantic_checks
from DRC.DRCParser import DRCParser
from DRC.SQLite3 import SQLite3
from DLOG.DLOG import (
    construct_data_structure, convert_datalog_query_to_ra, generate_sql,
    semantic_checks as dlog_checks,
)
from DLOG.DLOGParser import DLOGParser
from RAP.RAP import RAPParser, generateSQL, semantic_checks as ra_checks, set_temp_table_names


class DRCPipelineTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = str(Path(self.directory.name) / 'queries.db')
        self.db = SQLite3()
        self.db.open(self.path)
        self.addCleanup(lambda: self.db.close())
        self.db.conn.executescript("""
            CREATE TABLE actors(name TEXT);
            INSERT INTO actors VALUES ('Alice'), ('Bob'), ('Idle'), ('O''Brien');
            CREATE TABLE movies(title TEXT, director TEXT);
            INSERT INTO movies VALUES ('Good','Kurosawa'), ('Bad','Other');
            CREATE TABLE acts(title TEXT, actor TEXT);
            INSERT INTO acts VALUES ('Good','Alice'), ('Good','Bob'), ('Bad','Bob');
            CREATE TABLE numbers(n INTEGER);
            INSERT INTO numbers VALUES (-1), (0), (1), (2);
            CREATE TABLE pairs(x INTEGER, y INTEGER);
            INSERT INTO pairs VALUES (1,1), (1,2), (2,1), (0,1);
            CREATE TABLE metrics("count" INTEGER);
            INSERT INTO metrics VALUES (1);
        """)
        self.db.conn.commit()
        # Refresh the schema after creating the fixture.
        self.db.close()
        self.db = SQLite3()
        self.db.open(self.path)

    def assert_query(self, query, expected):
        result = process_drc_query(query, self.path)
        self.assertEqual(set(result['rows']), set(expected))
        self.assertEqual(len(result['rows']), len(set(result['rows'])))
        rules = DLOGParser().parse(result['dlog'])
        predicates = construct_data_structure(rules)
        self.assertEqual(dlog_checks(self.db, predicates), 'OK')
        direct_sql = generate_sql(rules[0][0][1], predicates, db=self.db)
        self.assertEqual(set(self.db.conn.execute(direct_sql)), set(expected))
        reparsed = RAPParser().parse(result['ra'])
        set_temp_table_names(reparsed)
        self.assertEqual(ra_checks(reparsed, self.db), 'OK')
        self.assertEqual(set(self.db.conn.execute(generateSQL(reparsed, self.db))), set(expected))
        return result

    def test_paper_query_and_universal_form(self):
        expected = [('Alice',), ('Idle',), ("O'Brien",)]
        for formula in (
            "not exists[M](acts(M,A) and not movies(M,'Kurosawa'))",
            "forall[M](acts(M,A) -> movies(M,'Kurosawa'))",
            "forall[M](not acts(M,A) or movies(M,'Kurosawa'))",
        ):
            with self.subTest(formula=formula):
                self.assert_query("{A | actors(A) and " + formula + "}", expected)

    def test_existential_and_comparison_order(self):
        self.assert_query("{A | exists[M](movies(M,'Kurosawa') and acts(M,A))}",
                          [('Alice',), ('Bob',)])
        self.assert_query("{N | 0 <= N and N < 2 and numbers(N)}", [(0,), (1,)])

    def test_disjunction_matches_variable_sets_not_order(self):
        self.assert_query("{X,Y | pairs(X,Y) or pairs(Y,X)}",
                          [(1, 1), (1, 2), (2, 1), (0, 1), (1, 0)])
        self.assert_query("{A | actors(A) and (actors(A) or not actors(A))}",
                          [('Alice',), ('Bob',), ('Idle',), ("O'Brien",)])

    def test_negation_preserves_all_columns(self):
        self.assert_query("{X,Y | pairs(X,Y) and not numbers(Y)}", [])
        self.assert_query("{X,Y | pairs(X,Y) and not X = Y}", [(1, 2), (2, 1), (0, 1)])
        self.assert_query("{X | not X = 0 and not X = 1 and numbers(X)}", [(-1,), (2,)])

    def test_repeated_variables(self):
        self.assert_query("{X | pairs(X,X)}", [(1,)])

    def test_uncorrelated_and_constant_only_subformulas(self):
        self.assert_query("{A | actors(A) and exists[M](movies(M,'Kurosawa'))}",
                          [('Alice',), ('Bob',), ('Idle',), ("O'Brien",)])
        self.assert_query("{A | actors(A) and not movies('Missing','Other')}",
                          [('Alice',), ('Bob',), ('Idle',), ("O'Brien",)])
        self.assert_query("{A | actors(A) and movies('Bad','Other')}",
                          [('Alice',), ('Bob',), ('Idle',), ("O'Brien",)])

    def test_shadowed_quantifiers_and_case_sensitive_variables(self):
        self.assert_query("{A | actors(A) and exists[A](numbers(A))}",
                          [('Alice',), ('Bob',), ('Idle',), ("O'Brien",)])
        self.assert_query("{x,X | pairs(x,X) and x < X}", [(0, 1), (1, 2)])

    def test_literals_survive_all_translations(self):
        self.assert_query("{A | actors(A) and A = 'O''Brien'}", [("O'Brien",)])
        self.assert_query("{N | numbers(N) and N >= -1 and N < 0.5}", [(-1,), (0,)])

    def test_invalid_queries_rejected_before_ra(self):
        queries = [
            "{A | not actors(A)}",
            "{A | actors(A) or not actors(A)}",
            "{A | actors(A) or exists[M](movies(M,'Other'))}",
            "{A | actors(A) and not acts(M,A)}",
            "{A,M | actors(A) and not acts(M,A)}",
            "{A | actors(A) and exists[M](not movies(M,'Other'))}",
            "{A | actors(A) and exists[M](M > 1)}",
            "{A | actors(A) and A > 3}",
            "{A | actors(A) and 3 < A}",
            "{A | missing(A)}",
            "{A | acts(A)}",
            "{A | actors(1)}",
            "{A,A | actors(A)}",
            "{A | actors(A) and exists[M,M](movies(M,'Other'))}",
            "{A | actors(A) and exists[M](actors(A))}",
            "{A | actors(A) and exists[M](movies(M,'Other')) and M = 'Bad'}",
        ]
        for query in queries:
            with self.subTest(query=query):
                tree = DRCParser().parse(query)
                self.assertNotEqual(semantic_checks(tree, self.db), 'OK')
                with patch('DRC.DRC.generate_ra') as generate:
                    with self.assertRaises(ValueError):
                        process_drc_query(query, self.path)
                    generate.assert_not_called()

    def test_parser_rejects_malformed_input_and_respects_precedence(self):
        parser = DRCParser()
        for query in ("", "{A | actors(A)", "{A | actors(A) @}", "{A | actors(A)} junk"):
            with self.subTest(query=query):
                with self.assertRaises((TypeError, ValueError)):
                    parser.parse(query)
        tree = parser.parse("{X | numbers(X) or numbers(X) and X = 0}")
        self.assertEqual(tree['child']['type'], 'or')
        self.assertEqual(tree['child']['right']['type'], 'and')

    def test_generated_names_do_not_collide_with_database(self):
        self.db.conn.executescript("CREATE TABLE answer(n INTEGER); CREATE TABLE drc_filtered_1(n INTEGER);")
        result = self.assert_query("{X | numbers(X) and X >= 0}", [(0,), (1,), (2,)])
        self.assertNotIn('answer(', result['dlog'])
        self.assertNotIn('drc_filtered_1(', result['dlog'])

    def test_translation_keeps_names_and_disambiguates_only_when_needed(self):
        result = self.assert_query(
            "{A | actors(A) and not exists[M](acts(M,A) and not movies(M,'Kurosawa'))}",
            [('Alice',), ('Idle',), ("O'Brien",)],
        )
        self.assertIn('answer(A)', result['dlog'])
        self.assertIn('acts(M,A)', result['dlog'])
        self.assertIn('drc_exists_m_', result['dlog'])
        self.assertNotIn('temp', result['dlog'])
        tree = RAPParser().parse(result['ra'])
        self.assertEqual(ra_checks(tree, self.db), 'OK')
        self.assertEqual(tree.get_attributes(), ['A'])
        self.assertIn("DIRECTOR='Kurosawa'", result['ra'])
        self.assert_query("{_X | numbers(_X)}", [(-1,), (0,), (1,), (2,)])
        self.assert_query("{project | numbers(project)}", [(-1,), (0,), (1,), (2,)])
        self.assert_query("{MOVIES_DIRECTOR_2 | numbers(MOVIES_DIRECTOR_2) and movies('Bad','Other')}",
                          [(-1,), (0,), (1,), (2,)])

    def test_paper_translation_is_compact_and_intermediate_schemas_remain_valid(self):
        result = self.assert_query(
            "{A | actors(A) and not exists[M](acts(M,A) and not movies(M,'Kurosawa'))}",
            [('Alice',), ('Idle',), ("O'Brien",)],
        )
        self.assertEqual(result['dlog'].count(':-'), 2)
        self.assertIn('answer(A) :- actors(A), not ', result['dlog'])
        tree = RAPParser().parse(result['ra'])
        self.assertEqual(ra_checks(tree, self.db), 'OK')
        set_temp_table_names(tree)
        nodes = []
        pending = [tree]
        while pending:
            node = pending.pop()
            nodes.append(node)
            pending.extend(child for child in (node.get_left_child(), node.get_right_child()) if child)
            cursor = self.db.conn.execute(generateSQL(node, self.db))
            self.assertEqual([column[0].upper() for column in cursor.description], node.get_attributes())
        self.assertLessEqual(len(nodes), 15)
        self.assertLessEqual(sum(node.get_node_type() == 'rename' for node in nodes), 2)

    def test_positive_exists_and_root_disjunction_do_not_need_wrapper_predicates(self):
        result = self.assert_query(
            "{A | exists[M,D](acts(M,A) and movies(M,D) and D = 'Kurosawa')}",
            [('Alice',), ('Bob',)],
        )
        self.assertEqual(result['dlog'].count(':-'), 1)
        result = self.assert_query("{Y,X | pairs(X,Y) or pairs(Y,X)}",
                                   [(1, 1), (1, 2), (2, 1), (0, 1), (1, 0)])
        self.assertEqual(result['dlog'].count(':-'), 2)
        self.assertNotIn('drc_', result['dlog'])

    def test_optimization_keeps_set_results_and_reserved_column_names(self):
        self.db.conn.executescript("""
            INSERT INTO actors VALUES ('Alice');
            INSERT INTO numbers VALUES (0);
            INSERT INTO pairs VALUES (1,2);
        """)
        self.assert_query("{A | actors(A)}", [('Alice',), ('Bob',), ('Idle',), ("O'Brien",)])
        self.assert_query(
            "{A | actors(A) and not exists[M](acts(M,A) and not movies(M,'Kurosawa'))}",
            [('Alice',), ('Idle',), ("O'Brien",)],
        )
        self.assert_query("{X | metrics(X) and X > 0}", [(1,)])

    def test_ra_rewrites_preserve_column_order_join_keys_and_null_behavior(self):
        self.db.conn.executescript("""
            INSERT INTO numbers VALUES (NULL), (NULL);
            INSERT INTO pairs VALUES (NULL,1);
        """)
        queries = [
            "p(X,Y) :- pairs(X,Y). answer(Y,X) :- p(X,Y), numbers(Y). $",
            "p(X,Y) :- pairs(X,Y). q(Y,X) :- pairs(X,Y). answer(A,B) :- p(A,B), q(B,A). $",
            "answer(X,Y) :- pairs(X,Y). answer(X,Y) :- pairs(Y,X), X = 0. $",
            "answer(N,X) :- numbers(X), pairs(N,X). $",
            "answer(X,Y) :- pairs(X,Y), numbers(2). $",
            "answer(X,Y) :- metrics(X), numbers(Y). $",
            "answer(X) :- numbers(X), pairs(_,1). $",
            "answer(X,Y) :- pairs(X,Y), not numbers(X). $",
            "answer(X,Y) :- pairs(X,Y), not pairs(Y,X). $",
        ]
        for query in queries:
            with self.subTest(query=query):
                with patch('DLOG.DLOG._optimize_ra', side_effect=lambda tree, db: tree):
                    before = convert_datalog_query_to_ra(query, self.path)
                after = convert_datalog_query_to_ra(query, self.path)
                self.assertEqual(after.get_attributes(), before.get_attributes())
                self.assertEqual(
                    Counter(self.db.conn.execute(generateSQL(after, self.db))),
                    Counter(self.db.conn.execute(generateSQL(before, self.db))),
                )

    def test_dlog_safety_checks_reject_unbound_variables(self):
        for query in (
            "answer(X) :- not numbers(X). $",
            "answer(X) :- numbers(Y), X > Y. $",
            "answer(X) :- numbers(X), not pairs(X,Y). $",
            "answer(X) :- numbers(X), pairs(X). $",
        ):
            with self.subTest(query=query):
                predicates = construct_data_structure(DLOGParser().parse(query))
                self.assertNotEqual(dlog_checks(self.db, predicates), 'OK')

    def test_direct_dlog_negation_and_repeated_variables(self):
        for query, expected in (
            ("answer(X,Y) :- pairs(X,Y), not numbers(X). $", []),
            ("answer(X,Y) :- numbers(X), pairs(X,Y), not pairs(X,2). $", [(0, 1), (2, 1)]),
            ("answer(X) :- pairs(X,X). $", [(1,)]),
            ("answer(X,Y) :- pairs(X,Y), not numbers(0). $", []),
            ("answer(X) :- numbers(X), numbers(X). $", [(-1,), (0,), (1,), (2,)]),
            ("answer(X,Y) :- numbers(X), numbers(Y), X < Y. $",
             [(-1, 0), (-1, 1), (-1, 2), (0, 1), (0, 2), (1, 2)]),
            ("answer(X,Y) :- pairs(X,Y), not pairs(Y,X). $", [(0, 1)]),
            ("answer(X) :- numbers(X), numbers(1). $", [(-1,), (0,), (1,), (2,)]),
            ("answer(X) :- numbers(X), not numbers(0). $", []),
        ):
            with self.subTest(query=query):
                tree = convert_datalog_query_to_ra(query, self.path)
                self.assertEqual(set(self.db.conn.execute(generateSQL(tree, self.db))), set(expected))


if __name__ == '__main__':
    unittest.main()
