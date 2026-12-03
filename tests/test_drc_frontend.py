import os
import json
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlencode, urlsplit
from plotly.utils import PlotlyJSONEncoder

from app import app
from pages.DRCViz import DRC_EXAMPLES, get_db_files, load_docs_drc
from pages.home import layout as home_layout


class DRCFrontendTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.client = app.server.test_client()
        cls.client.get('/drc')
        cls.database = next(option['value'] for option in get_db_files()
                            if os.path.basename(option['value']) == 'movies2.db')

    def invoke(self, output_id, inputs, states=(), trigger=None):
        for key, metadata in app.callback_map.items():
            outputs = metadata['output']
            outputs = outputs if isinstance(outputs, list) else [outputs]
            if (any(output.component_id == output_id for output in outputs)
                    and {entry['id'] for entry in metadata['inputs']} == {item[0] for item in inputs}):
                break
        else:
            self.fail(f"No callback for {output_id}")
        payload = {
            'output': key,
            'outputs': [{'id': out.component_id, 'property': out.component_property} for out in outputs],
            'inputs': [{'id': node, 'property': prop, 'value': value} for node, prop, value in inputs],
            'state': [{'id': node, 'property': prop, 'value': value} for node, prop, value in states],
            'changedPropIds': [trigger or f"{inputs[0][0]}.{inputs[0][1]}"],
        }
        if not isinstance(metadata['output'], list):
            payload['outputs'] = payload['outputs'][0]
        response = self.client.post('/_dash-update-component', json=payload)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.get_json()['response']

    def submit(self, query=None, trigger='drc-submit.n_clicks', database=None,
               question='Find all actors.'):
        return self.invoke('drc-result', [
            ('drc-submit', 'n_clicks', 1),
            ('drc-reset', 'n_clicks', 0),
            ('drc-db-dropdown', 'value', database or self.database),
            ('drc-generate-btn', 'n_clicks', 1 if trigger.startswith('drc-generate') else 0),
        ], [('drc-query-input', 'value', query or DRC_EXAMPLES[0][1]),
            ('drc-natural-language-input', 'value', question)], trigger)

    def test_generation_repairs_unsafe_candidate_without_executing(self):
        accepted = '{A | actors(A)}'
        responses = [
            {'capabilities': ['completion']},
            {'done': True, 'message': {'content': json.dumps({'query': '{A | not actors(A)}'})}},
            {'done': True, 'message': {'content': json.dumps({'query': accepted})}},
        ]
        with patch('DRC.Ollama._request', side_effect=responses), \
                patch('pages.DRCViz.process_drc_query') as execute:
            response = self.submit(trigger='drc-generate-btn.n_clicks')
        execute.assert_not_called()
        self.assertEqual(response['drc-query-input']['value'], accepted)
        self.assertIsNone(response['drc-result']['data'])
        self.assertEqual(response['drc-graph']['elements'], [])
        self.assertIn('Nothing was executed', response['drc-generation-status']['children'])
        self.assertEqual(response['drc-error']['children'], '')
        self.assertEqual(self.submit(accepted)['drc-result']['data']['columns'], ['A'])

    def test_generation_failure_preserves_input_and_clears_old_output(self):
        from DRC.Ollama import OllamaGenerationError

        with patch('DRC.Ollama._request', side_effect=OllamaGenerationError('Local model missing')):
            response = self.submit(trigger='drc-generate-btn.n_clicks')
        self.assertNotIn('drc-query-input', response)
        self.assertIsNone(response['drc-result']['data'])
        self.assertEqual(response['drc-graph']['elements'], [])
        self.assertIn('Local model missing', response['drc-error']['children'])
        with patch('DRC.Ollama._request') as request:
            missing_question = self.submit(trigger='drc-generate-btn.n_clicks', question='')
            missing_database = self.submit(trigger='drc-generate-btn.n_clicks', database='/missing.db')
        request.assert_not_called()
        self.assertIn('natural-language question', missing_question['drc-error']['children'])
        self.assertIn('available database', missing_database['drc-error']['children'])

    def test_optional_model_setup_and_manual_mode(self):
        status = {'available': False, 'model': 'gemma4:e4b', 'message': 'Local Ollama is unavailable.'}
        with patch('pages.DRCViz.get_ollama_status', return_value=status):
            unavailable = self.invoke('drc-ollama-status', [('drc-check-ollama', 'n_clicks', 0)])
        self.assertFalse(unavailable['drc-ollama-status']['data']['available'])
        self.assertEqual(unavailable['drc-ollama-setup-panel']['style']['display'], 'block')
        self.assertTrue(unavailable['drc-ollama-setup-panel']['open'])
        self.assertIn('ollama pull gemma4:e4b', unavailable['drc-generate-tooltip']['title'])
        self.assertIn('ollama.com/download', unavailable['drc-generate-tooltip']['title'])
        self.assertIn('ollama serve', str(unavailable['drc-ollama-setup']['children']))
        with patch('pages.DRCViz.generate_drc_candidate') as generate:
            self.assertIsNotNone(self.submit()['drc-result']['data'])
        generate.assert_not_called()
        status = dict(status, available=True, message='Local Ollama is ready.')
        with patch('pages.DRCViz.get_ollama_status', return_value=status):
            available = self.invoke('drc-ollama-status', [('drc-check-ollama', 'n_clicks', 1)])
        self.assertTrue(available['drc-ollama-status']['data']['available'])
        self.assertEqual(available['drc-ollama-setup-panel']['style']['display'], 'none')

    def test_submit_renders_validated_graph_and_result(self):
        response = self.submit()
        result = response['drc-result']['data']
        self.assertEqual(result['columns'], ['A'])
        self.assertEqual(result['rows'], [['Akari'], ['Nakadai'], ['Watari']])
        self.assertEqual(response['drc-error']['children'], '')
        nodes = [e['data'] for e in response['drc-graph']['elements'] if 'id' in e['data']]
        self.assertEqual(nodes[0]['label'], 'ANSWER [A]')
        self.assertTrue(any(node['type'] == 'exists' for node in nodes))

    def test_fullscreen_cycle_keeps_shared_layout_and_exit_control(self):
        dependencies = self.client.get('/_dash-dependencies').get_json()
        for graph, checklist, overlay in [
            ('drc-graph', 'drc-fullscreen-checklist', 'drc-fullscreen-checklist-overlay'),
            ('datalog-graph', 'datalog-fullscreen-checklist', 'datalog-fullscreen-checklist-overlay'),
            ('cytoscape-tree', 'fullscreen-checklist', 'fullscreen-checklist-overlay'),
        ]:
            with self.subTest(graph=graph):
                writers = [entry for entry in dependencies
                           if f'{graph}.className' in entry['output']]
                self.assertEqual(len(writers), 1)
                fullscreen = self.invoke(graph, [(checklist, 'value', ['fullscreen'])])
                self.assertIn('workspace-graph--fullscreen', fullscreen[graph]['className'])
                self.assertIn('fullscreen-control--fullscreen', fullscreen[overlay]['className'])
                restored = self.invoke(graph, [(checklist, 'value', [])])
                self.assertEqual(restored[graph]['className'], 'workspace-graph')
                self.assertEqual(restored[overlay]['className'], 'fullscreen-control')
                self.assertNotIn('style', restored[graph])

    def test_workspace_inputs_are_in_open_collapsible_panels(self):
        from pages import DRCViz, DlogViz, RAViz, LambdaViz

        for layout, input_ids in [
            (DRCViz.layout, {'drc-natural-language-input', 'drc-query-input'}),
            (DlogViz.layout, {'datalog-query-input'}),
            (RAViz.layout, {'query-input'}),
            (LambdaViz.layout, {'lambdaex'}),
        ]:
            with self.subTest(inputs=input_ids):
                tree = json.loads(json.dumps(layout, cls=PlotlyJSONEncoder))

                def walk(node):
                    if isinstance(node, list):
                        for child in node:
                            yield from walk(child)
                    elif isinstance(node, dict):
                        yield node
                        yield from walk(node.get('props', {}).get('children'))

                panels = [node for node in walk(tree)
                          if node.get('props', {}).get('className') == 'input-container']
                self.assertEqual(len(panels), 1)
                panel = panels[0]
                self.assertEqual(panel['type'], 'Details')
                self.assertTrue(panel['props']['open'])
                self.assertEqual(panel['props']['children'][0]['type'], 'Summary')
                self.assertTrue(input_ids.issubset(
                    {node.get('props', {}).get('id') for node in walk(panel)
                     if isinstance(node.get('props', {}).get('id'), str)}))

    def test_translation_sections_are_inside_database_sidebars(self):
        from pages import DRCViz, DlogViz, RAViz

        def walk(node):
            if isinstance(node, list):
                for child in node:
                    yield from walk(child)
            elif isinstance(node, dict):
                yield node
                yield from walk(node.get('props', {}).get('children'))

        for layout, translation_id in [
            (DRCViz.layout, 'drc-translations'),
            (DlogViz.layout, 'datalog-translations'),
            (RAViz.layout, 'ra-translations'),
        ]:
            with self.subTest(translation_id=translation_id):
                tree = json.loads(json.dumps(layout, cls=PlotlyJSONEncoder))
                sidebar = next(node for node in walk(tree)
                               if node.get('props', {}).get('className') == 'right-section')
                self.assertIn(translation_id,
                              {node.get('props', {}).get('id') for node in walk(sidebar)
                               if isinstance(node.get('props', {}).get('id'), str)})

    def test_invalid_submit_reset_and_database_change_clear_results(self):
        with patch('DRC.DRC.generate_ra') as generate:
            response = self.submit('{A | not actors(A)}')
            self.assertIsNone(response['drc-result']['data'])
            self.assertEqual(response['drc-graph']['elements'], [])
            self.assertIn('Safety error', response['drc-error']['children'])
            generate.assert_not_called()
        reset = self.submit(trigger='drc-reset.n_clicks')
        self.assertIsNone(reset['drc-result']['data'])
        self.assertEqual(reset['drc-query-input']['value'], '')
        changed = self.submit(trigger='drc-db-dropdown.value')
        self.assertIsNone(changed['drc-result']['data'])
        self.assertNotIn('drc-query-input', changed)
        invalid_db = self.submit(database='/not/an/available/database.db')
        self.assertIn('available database', invalid_db['drc-error']['children'])

    def test_inspection_evaluates_only_safe_standalone_nodes(self):
        response = self.submit()
        result = response['drc-result']['data']
        nodes = [e['data'] for e in response['drc-graph']['elements'] if 'id' in e['data']]
        predicate = next(node for node in nodes if node['label'].startswith('acts('))
        selected = self.invoke('drc-selection', [
            ('drc-result', 'data', result),
            ('drc-graph', 'tapNodeData', predicate),
        ], [('drc-db-dropdown', 'value', self.database)], 'drc-graph.tapNodeData')
        self.assertEqual(selected['drc-selection']['data']['columns'], ['M', 'A'])
        self.assertGreater(len(selected['drc-selection']['data']['rows']), 0)
        negation = next(node for node in nodes if node['type'] == 'not')
        with patch('DRC.DRC.generate_ra') as generate:
            selected = self.invoke('drc-selection', [
                ('drc-result', 'data', result),
                ('drc-graph', 'tapNodeData', negation),
            ], [('drc-db-dropdown', 'value', self.database)], 'drc-graph.tapNodeData')
            self.assertIn('Standalone evaluation unavailable', selected['drc-selection']['data']['message'])
            generate.assert_not_called()

    def test_pagination_boundaries_empty_results_and_selection_reset(self):
        selection = {'columns': ['X'], 'rows': [[n] for n in range(10)],
                     'sql': 'SELECT X', 'title': 'Query result',
                     'database': self.database, 'dlog': 'answer(X) :- numbers(X). $'}

        def paginate(data, page, trigger):
            return self.invoke('drc-current-page', [
                ('drc-selection', 'data', data),
                ('drc-prev-page-btn', 'n_clicks', 0),
                ('drc-next-page-btn', 'n_clicks', 1),
            ], [('drc-current-page', 'data', page)], trigger)

        second = paginate(selection, 0, 'drc-next-page-btn.n_clicks')
        self.assertEqual(second['drc-current-page']['data'], 1)
        self.assertTrue(second['drc-next-page-btn']['disabled'])
        self.assertFalse(second['drc-prev-page-btn']['disabled'])
        self.assertIn('Rows 9-10 of 10', str(second['drc-results-panel']))
        reset = paginate(selection, 1, 'drc-selection.data')
        self.assertEqual(reset['drc-current-page']['data'], 0)
        empty = paginate(dict(selection, rows=[]), 1, 'drc-selection.data')
        self.assertIn('No rows returned.', str(empty['drc-results-panel']))
        self.assertEqual(empty['drc-next-page-btn']['style'], {'display': 'none'})
        cleared = paginate(None, 1, 'drc-selection.data')
        self.assertEqual(cleared['drc-current-page']['data'], 0)
        self.assertIn('Submit a DRC query', cleared['drc-results-panel']['children'])

    def test_translation_links_carry_database_and_dlog_autosubmits(self):
        result = self.submit()['drc-result']['data']
        response = self.invoke('drc-translations', [
            ('drc-result', 'data', result), ('drc-selection', 'data', result)])
        children = response['drc-translations']['children']['props']['children']
        links = [child['props'] for child in children if child and child['type'] == 'A']
        self.assertEqual(len(links), 2)
        for link, query in zip(links, (result['dlog'], result['ra'])):
            params = parse_qs(urlsplit(link['href']).query)
            self.assertEqual(params, {'db': ['movies2.db'], 'query': [query]})
        loaded = self.invoke(
            'datalog-db-dropdown',
            [('datalog-location', 'pathname', '/datalog'),
             ('datalog-location', 'search', '?' + urlencode({'db': 'movies2.db', 'query': result['dlog']}))],
            [('datalog-submit', 'n_clicks', None)],
        )
        self.assertEqual(loaded['datalog-query-input']['value'], result['dlog'])
        self.assertEqual(loaded['datalog-db-dropdown']['value'], 'movies2.db')
        self.assertEqual(loaded['datalog-submit']['n_clicks'], 1)

    def test_result_panel_has_table_without_navigation(self):
        result = self.submit()['drc-result']['data']
        response = self.invoke('drc-current-page', [
            ('drc-selection', 'data', result),
            ('drc-prev-page-btn', 'n_clicks', 0),
            ('drc-next-page-btn', 'n_clicks', 0),
        ], [('drc-current-page', 'data', 0)])
        panel = response['drc-results-panel']['children']['props']['children']
        visible = [child for child in panel if child is not None]
        self.assertEqual([child['type'] for child in visible], ['Table'])

    def test_selected_drc_node_link_is_in_sidebar(self):
        response = self.submit()
        result = response['drc-result']['data']
        node = next(e['data'] for e in response['drc-graph']['elements']
                    if e['data'].get('label', '').startswith('acts('))
        selection = self.invoke('drc-selection', [
            ('drc-result', 'data', result), ('drc-graph', 'tapNodeData', node),
        ], [('drc-db-dropdown', 'value', self.database)], 'drc-graph.tapNodeData')['drc-selection']['data']
        translations = self.invoke('drc-translations', [
            ('drc-result', 'data', result), ('drc-selection', 'data', selection)])
        children = translations['drc-translations']['children']['props']['children']
        selected_link = next(child['props'] for child in children
                             if child and child['props'].get('id') == 'drc-open-dlog')
        self.assertEqual(parse_qs(urlsplit(selected_link['href']).query),
                         {'db': ['movies2.db'], 'query': [selection['dlog']]})

    def test_datalog_selected_translation_is_in_sidebar_and_clears_on_database_change(self):
        from pages.DlogViz import parse_datalog_query, build_datalog_graph
        query = "answer(A) :- actors(A).$"
        parsed, message = parse_datalog_query(query, 'movies2.db')
        self.assertEqual(message, 'OK')
        parsed = json.loads(json.dumps(parsed, cls=PlotlyJSONEncoder))
        elements = build_datalog_graph(parsed['pred_dict'], parsed['dgraph'], parsed['rules'])
        node = next(element['data'] for element in elements
                    if element['data'].get('predicate_name') == 'answer')

        def select(database, trigger='datalog-graph.tapNodeData'):
            return self.invoke('datalog-translations', [
                ('datalog-graph', 'tapNodeData', node),
                ('datalog-current-page', 'data', 0),
                ('datalog-reset-tap-data', 'data', 0),
                ('datalog-submit', 'n_clicks', 1),
                ('datalog-db-dropdown', 'value', database),
            ], [('datalog-parsed-data', 'data', parsed),
                ('datalog-graph', 'elements', elements)], trigger)

        response = select('movies2.db')
        self.assertNotIn('RAViz', str(response['datalog-results-panel']))
        sidebar = response['datalog-translations']['children']['props']['children']
        link = next(child['props'] for child in sidebar if child['type'] == 'A')
        params = parse_qs(urlsplit(link['href']).query)
        self.assertEqual(params['db'], ['movies2.db'])
        self.assertTrue(params['query'][0].endswith(';'))
        self.assertIn('SQL', str(sidebar))
        changed = select('company.db', 'datalog-db-dropdown.value')
        self.assertNotIn('/raviz?', str(changed['datalog-translations']))
        stale = select('company.db')
        self.assertIn('Submit the query again', stale['datalog-results-panel']['children'])

    def test_ra_selected_sql_is_in_sidebar(self):
        from RAP.RAP import generate_tree_from_query
        from pages.RAViz import json_to_cytoscape_elements, SQLite3

        db = SQLite3()
        db.open(self.database)
        tree = generate_tree_from_query('actors;', db, node_counter=[0])
        db.close()
        node = json_to_cytoscape_elements(tree)[0]['data']
        response = self.invoke('ra-translations', [
            ('cytoscape-tree', 'tapNodeData', node),
            ('db-dropdown', 'value', 'movies2.db'),
            ('current-page', 'data', 0),
            ('reset-tap-data', 'data', 0),
        ], [('tree-store', 'data', tree), ('db-path-store', 'data', self.database)],
            'cytoscape-tree.tapNodeData')
        self.assertIn('SELECT', str(response['ra-translations']).upper())
        self.assertNotIn('SQL', str(response['node-table-placeholder']))

    def test_clicking_example_code_inserts_exact_query(self):
        pattern = '{"index":["ALL"],"type":"drc-example"}'
        response = self.invoke('drc-query-input', [(pattern, 'n_clicks', [0, 1, 0, 0])],
                               trigger='{"index":1,"type":"drc-example"}.n_clicks')
        self.assertEqual(response['drc-query-input']['value'], DRC_EXAMPLES[1][1])

    def test_documentation_is_drc_specific(self):
        self.assertIn('Domain Relational Calculus', load_docs_drc(1).children)
        self.assertIn('equality-only', load_docs_drc(1).children.lower())

    def test_navigation_marks_only_the_current_route(self):
        routes = {'/': 'nav-home', '/drc': 'nav-drc', '/datalog': 'nav-dlog',
                  '/raviz': 'nav-ra', '/lambda': 'nav-lambda'}
        for path, current in routes.items():
            with self.subTest(path=path):
                response = self.invoke('nav-home', [('url', 'pathname', path)])
                for nav_id in routes.values():
                    self.assertEqual(response[nav_id]['aria-current'],
                                     'page' if nav_id == current else None)
                    self.assertEqual('is-active' in response[nav_id]['className'], nav_id == current)

    def test_home_and_navigation_separate_pipeline_from_lambda(self):
        components = json.loads(json.dumps([app.layout, home_layout], cls=PlotlyJSONEncoder))
        groups = {}

        def links(node):
            if isinstance(node, list):
                return set().union(*(links(child) for child in node))
            if not isinstance(node, dict):
                return set()
            props = node.get('props', {})
            if isinstance(props.get('id'), str):
                groups[props['id']] = node
            href = {props['href']} if 'href' in props else set()
            return href | links(props.get('children'))

        links(components)
        pipeline_routes = {'/drc', '/datalog', '/raviz'}
        self.assertEqual(links(groups['nav-database-group']), pipeline_routes)
        self.assertEqual(links(groups['database-pipeline']), pipeline_routes)
        self.assertEqual(links(groups['nav-lambda-group']), {'/lambda'})
        self.assertEqual(links(groups['home-lambda-workspace']), {'/lambda'})

    def test_ra_link_initializes_inputs_before_building_tree(self):
        result = self.submit()['drc-result']['data']
        loaded = self.invoke('initial-load', [
            ('ra-location', 'pathname', '/raviz'),
            ('ra-location', 'search', '?' + urlencode({'db': 'movies2.db', 'query': result['ra']})),
        ], [('initial-load', 'data', False)])
        self.assertEqual(loaded['db-dropdown']['value'], 'movies2.db')
        self.assertEqual(loaded['query-input']['value'], result['ra'])
        self.assertTrue(loaded['initial-load']['data'])
        rendered = self.invoke('tree-store', [
            ('submit-btn', 'n_clicks', None),
            ('db-dropdown', 'value', 'movies2.db'),
            ('initial-load', 'data', True),
        ], [('query-input', 'value', result['ra']), ('reset-tap-data', 'data', 0)],
            'initial-load.data')
        self.assertGreater(len(rendered['cytoscape-tree']['elements']), 0)
        self.assertEqual(rendered['error-div']['children'], '')


if __name__ == '__main__':
    unittest.main()
