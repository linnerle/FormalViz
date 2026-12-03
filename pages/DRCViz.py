import dash
import dash_cytoscape as cyto
from dash import html, dcc, callback, clientside_callback, Output, Input, State, ALL, no_update
import os
import sqlite3
from urllib.parse import urlencode
from DRC.DRC import process_drc_query
from DRC.Ollama import generate_drc_candidate, get_ollama_status
from DRC.SQLite3 import SQLite3
from ui_components import (
    TREE_NODE_STYLE, TREE_EDGE_STYLE, TREE_SELECTED_STYLE,
    RELATION_NODE_STYLE, LOGIC_NODE_STYLE, NEGATION_NODE_STYLE,
    tree_legend, fullscreen_classes,
)

cyto.load_extra_layouts()

dash.register_page(
    __name__,
    path='/drc',
    name='DRC Visualizer',
    order=4
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS_PATH = os.path.join(BASE_DIR, '..', 'assets')
DB_FOLDER = os.path.join(BASE_DIR, '..', 'databases')
PAGE_SIZE = 8
DRC_EXAMPLES = [
    ("Actors who act only in Kurosawa movies",
     "{A | actors(A) and not exists[M](acts(M,A) and not movies(M,'Kurosawa'))}"),
    ("The same query using forall",
     "{A | actors(A) and forall[M](acts(M,A) -> movies(M,'Kurosawa'))}"),
    ("Actors in a Kurosawa movie",
     "{A | exists[M](acts(M,A) and movies(M,'Kurosawa'))}"),
    ("Actors who do not act in any movie",
     "{A | actors(A) and not exists[M](acts(M,A))}"),
]


def get_db_files():
    return [{'label': f, 'value': os.path.join(DB_FOLDER, f)}
            for f in os.listdir(DB_FOLDER) if f.endswith('.db')]


def get_md_file_content(filename):
    file_path = os.path.join(ASSETS_PATH, filename)
    with open(file_path, 'r') as file:
        return file.read()

drc_cytoscape_stylesheet = [
    {
        'selector': 'node',
        'style': TREE_NODE_STYLE.copy()
    },
    {
        'selector': '.relation-node',
        'style': RELATION_NODE_STYLE.copy()
    },
    {
        'selector': '.and-node, .or-node',
        'style': LOGIC_NODE_STYLE.copy()
    },
    {
        'selector': '.not-node',
        'style': NEGATION_NODE_STYLE.copy()
    },
    {
        'selector': 'edge',
        'style': TREE_EDGE_STYLE.copy()
    },
    {
        'selector': ':selected',
        'style': {
            **TREE_SELECTED_STYLE,
            'font-weight': 'bold',
        }
    }
]

layout = html.Div([
    html.Div(id='drc-page-content'),
    dcc.Store(id='drc-result'),
    dcc.Store(id='drc-selection'),
    dcc.Store(id='drc-resize-ready'),
    dcc.Store(id='drc-ollama-status'),
    dcc.Store(id='drc-busy', data=False),
    dcc.Store(id="drc-current-page", data=0),
    html.Div(id="drc-app-container", className="workspace-layout", children=[
        html.Div(id="drc-left-section", className="left-section", children=[
            html.Details(className="input-container", open=True, children=[
                html.Summary("Query inputs"),
                html.Div(className="header-dropdown-container", children=[
                    html.H3(id="drc-db-name-header"),
                    dcc.Dropdown(
                        id="drc-db-dropdown",
                        options=get_db_files(),
                        placeholder="Select a database"
                    ),
                ]),
                dcc.Textarea(
                    id="drc-natural-language-input",
                    placeholder="Enter your question in natural language...",
                    className="query-input query-input--question",
                    value=""
                ),
                html.Div(id='drc-generate-tooltip',
                         title="Checking Ollama. Manual DRC works without a model.",
                         className='generation-control', children=[
                    html.Button("Generate candidate DRC with Ollama",
                                id="drc-generate-btn",
                                className="button button--full",
                                disabled=True)
                ]),
                html.Details([
                    html.Summary("Optional AI: local setup"),
                    dcc.Loading(html.Div(id='drc-ollama-setup'), type='default'),
                    html.Button("Check setup", id='drc-check-ollama', className='button'),
                ], id='drc-ollama-setup-panel', open=True,
                   style={'display': 'none', 'marginBottom': '10px'}),
                dcc.Loading(
                    html.Div(id='drc-generation-status', role='status'),
                    type='default',
                ),
                dcc.Textarea(
                    id="drc-query-input",
                    placeholder="Enter DRC query...",
                    className="query-input"
                ),
                html.Div(className="control-section", children=[
                    html.Button("Submit", id="drc-submit",
                                className="button button--submit"),
                    html.Button("Reset", id="drc-reset",
                                className="button"),
                ]),
                html.Div(id='drc-error', role='alert'),
            ]),
            html.Div(id="drc-tree-table-container", className="tree-table-container", children=[
                cyto.Cytoscape(
                    id='drc-graph',
                    layout={
                        'name': 'dagre',
                        'rankDir': 'TB',
                        'rankSep': 120,
                        'nodeSep': 170,
                        'edgeSep': 30,
                        'padding': 30,
                        'animate': False
                    },
                    elements=[],
                    stylesheet=drc_cytoscape_stylesheet,
                    userZoomingEnabled=True,
                    userPanningEnabled=True,
                    autoungrabify=False,
                    minZoom=0.3,
                    maxZoom=2.0,
                    className='workspace-graph',
                    style={},
                ),
                html.Div(
                    id="drc-fullscreen-checklist-overlay",
                    className="fullscreen-control",
                    children=[
                        dcc.Checklist(
                            id="drc-fullscreen-checklist",
                            options=[
                                {'label': 'Fullscreen', 'value': 'fullscreen'}],
                            value=[],
                        ),
                    ]
                ),
                html.Div(id="drc-tree-table-divider", className="divider",
                         title="Drag to resize tree and results. Arrow keys also resize.",
                         **{'aria-label': 'Resize tree and results panels'}),
                html.Div(
                    id="drc-results-section",
                    className="table-and-pagination",
                    children=[
                        html.Div(id='drc-results-panel', className="results-panel",
                                 children="Submit a DRC query to see results."),
                        html.Div(
                            [
                                html.Button(
                                    "Previous", id="drc-prev-page-btn", n_clicks=0, style={'display': 'none'}),
                                html.Button(
                                    "Next", id="drc-next-page-btn", n_clicks=0, style={'display': 'none'})
                            ],
                            className="pagination-buttons"
                        ),
                        tree_legend("drc-legend-container", [
                            ('operator', ['IDB', html.Br(), 'Predicate']),
                            ('relation', ['EDB', html.Br(), 'Predicate']),
                            ('selected', 'Selected'),
                        ]),
                    ]
                )
            ]),
        ]),
        html.Div(id="drc-divider", className="divider",
                 title="Drag to resize workspace and sidebar. Arrow keys also resize.",
                 **{'aria-label': 'Resize workspace and sidebar'}),
        html.Div(id="drc-right-section", className="right-section", children=[
            html.Div(id="drc-documentation-placeholder", className="documentation-links", children=[
                html.Button(
                    "Documentation",
                    id="drc-open-docs",
                    n_clicks=0,
                    className="modal-trigger"
                ),
                html.Button(
                    "Examples",
                    id="drc-open-queries",
                    n_clicks=0,
                    className="modal-trigger"
                ),
            ]),
            html.Details(id="drc-schema-container", className="sidebar-section", open=True, children=[
                html.Summary("Schema Information"),
                html.Div(id="drc-schema-info",
                         className="schema-info",
                         children="Select a database to see schema")
            ]),
            html.Div(id='drc-translations'),
        ]),
    ]),
    html.Div(id="drc-modal-docs", className="modal", style={"display": "none"}, children=[
        html.Div(className="modal-content", children=[
            html.Div(id="drc-button-container", className="modal-actions", children=[
                html.Button("Close", id="drc-close-docs-btn")
            ]),
            html.Div(id="drc-docs-body", className="markdown-content")
        ])
    ]),
    html.Div(id="drc-modal-queries", className="modal", style={"display": "none"}, children=[
        html.Div(className="modal-content", children=[
            html.Div(id="drc-query-button-container", className="modal-actions", children=[
                html.Button("Close", id="drc-close-queries-btn")
            ]),
            html.Div(id="drc-queries-body", className="markdown-content")
        ])
    ]),
], className='tool-workspace drc-workspace')


def _term(value, datatype):
    return "'" + value.replace("'", "''") + "'" if datatype == 'str' else str(value)


def format_formula(node):
    kind = node['type']
    if kind == 'query':
        return "{" + ",".join(node['varlist']) + " | " + format_formula(node['child']) + "}"
    if kind == 'predicate':
        return node['name'] + "(" + ",".join(_term(v, t) for v, t in node['args']) + ")"
    if kind == 'comp':
        return (f"{_term(node['left'], node['left_type'])} {node['op']} "
                f"{_term(node['right'], node['right_type'])}")
    if kind in ('and', 'or', 'implies'):
        operator = '->' if kind == 'implies' else kind
        return f"({format_formula(node['left'])} {operator} {format_formula(node['right'])})"
    if kind == 'not':
        return f"not ({format_formula(node['child'])})"
    if kind == 'exists':
        return f"exists[{','.join(node['varlist'])}]({format_formula(node['child'])})"
    raise ValueError(f"Unsupported DRC node: {kind}")


def build_drc_graph(tree):
    elements = []
    count = 0

    def visit(node, parent=None):
        nonlocal count
        node_id = f"drc-{count}"
        count += 1
        kind = node['type']
        if kind == 'query':
            label = "ANSWER [" + ", ".join(node['varlist']) + "]"
        elif kind == 'exists':
            label = "EXISTS [" + ", ".join(node['varlist']) + "]"
        elif kind in ('predicate', 'comp'):
            label = format_formula(node)
        else:
            label = '->' if kind == 'implies' else kind.upper()
        elements.append({
            'data': {'id': node_id, 'label': label, 'formula': format_formula(node),
                     'columns': node.get('free_var_list', []), 'type': kind},
            'classes': 'relation-node' if kind == 'predicate' else kind + '-node',
        })
        if parent is not None:
            elements.append({'data': {'source': parent, 'target': node_id}})
        for key in ('child', 'left', 'right'):
            if isinstance(node.get(key), dict):
                visit(node[key], node_id)

    visit(tree)
    return elements


def validate_drc_database(selected_db):
    if not selected_db:
        raise ValueError("Please select a database.")
    if selected_db not in {option['value'] for option in get_db_files()}:
        raise ValueError("Please select an available database.")


@callback(
    Output('drc-ollama-status', 'data'),
    Output('drc-generate-tooltip', 'title'),
    Output('drc-ollama-setup', 'children'),
    Output('drc-ollama-setup-panel', 'style'),
    Output('drc-ollama-setup-panel', 'open'),
    Input('drc-check-ollama', 'n_clicks'),
    running=[(Output('drc-check-ollama', 'disabled'), True, False)],
)
def check_drc_ollama(_):
    status = get_ollama_status()
    model = status['model']
    instructions = (
        f"Install Ollama from https://ollama.com/download, then run: ollama pull {model}. "
        "Start the Ollama app or run: OLLAMA_NO_CLOUD=1 ollama serve. "
        "Expand Optional AI: local setup below and click Check setup. "
        "Manual DRC works without a model."
    )
    title = ("Generate a locally validated candidate, then review and Submit."
             if status['available'] else status['message'] + "\n" + instructions)
    setup = [
        html.P(status['message'], role='status'),
        html.P("AI is optional. You can always type DRC and click Submit."),
        html.Ol([
            html.Li(html.A("Install Ollama", href='https://ollama.com/download',
                          target='_blank', rel='noopener noreferrer')),
            html.Li(["Download the model once in a terminal:", html.Pre(f"ollama pull {model}")]),
            html.Li(["Open the Ollama desktop app, or start it in a terminal:",
                     html.Pre("OLLAMA_NO_CLOUD=1 ollama serve")]),
            html.Li("Click Check setup, enter your question, then Generate candidate DRC."),
            html.Li("Review the validated candidate and click Submit to run it."),
        ]),
        html.P("Only your question and schema are sent to local Ollama, not database rows. "
               "The model download can be large. See Documentation for model configuration."),
    ]
    panel_style = {'display': 'none' if status['available'] else 'block', 'marginBottom': '10px'}
    return status, title, setup, panel_style, not status['available']


clientside_callback(
    "function(status, busy) { return !status || !status.available || !!busy; }",
    Output('drc-generate-btn', 'disabled'),
    Input('drc-ollama-status', 'data'),
    Input('drc-busy', 'data'),
)


def run_drc_submission(query, selected_db):
    validate_drc_database(selected_db)
    if not query or not query.strip():
        raise ValueError("Please enter a DRC query.")
    result = process_drc_query(query, selected_db)
    result['database'] = selected_db
    result['title'] = "Query result"
    return result


@callback(
    Output('drc-result', 'data'),
    Output('drc-graph', 'elements'),
    Output('drc-error', 'children'),
    Output('drc-query-input', 'value'),
    Output('drc-generation-status', 'children'),
    Input('drc-submit', 'n_clicks'),
    Input('drc-reset', 'n_clicks'),
    Input('drc-db-dropdown', 'value'),
    Input('drc-generate-btn', 'n_clicks'),
    State('drc-query-input', 'value'),
    State('drc-natural-language-input', 'value'),
    prevent_initial_call=True,
    running=[
        (Output('drc-submit', 'disabled'), True, False),
        (Output('drc-busy', 'data'), True, False),
        (Output('drc-check-ollama', 'disabled'), True, False),
        (Output('drc-reset', 'disabled'), True, False),
        (Output('drc-db-dropdown', 'disabled'), True, False),
        (Output('drc-natural-language-input', 'disabled'), True, False),
        (Output('drc-query-input', 'disabled'), True, False),
        (Output('drc-open-queries', 'disabled'), True, False),
    ],
)
def submit_drc_query(submit_clicks, reset_clicks, selected_db, generate_clicks, query, question):
    trigger = dash.ctx.triggered_id
    if trigger == 'drc-reset':
        return None, [], "", "", ""
    if trigger == 'drc-db-dropdown':
        return None, [], "", no_update, ""
    try:
        if trigger == 'drc-generate-btn':
            validate_drc_database(selected_db)
            candidate = generate_drc_candidate(question, selected_db)
            return None, [], "", candidate, (
                "Candidate passed syntax, schema, type and safety checks. "
                "Review whether it matches your question, then click Submit. Nothing was executed."
            )
        result = run_drc_submission(query, selected_db)
    except (TypeError, ValueError, sqlite3.Error) as error:
        return None, [], str(error), no_update, ""
    return result, build_drc_graph(result['tree']), "", no_update, ""


def inspect_drc_node(result, node_id, selected_db):
    if not result:
        return None
    if selected_db != result['database']:
        return {'message': "Submit the query again for the selected database."}
    nodes = [element['data'] for element in build_drc_graph(result['tree'])
             if element['data'].get('id') == node_id]
    if not nodes:
        return {'message': "Select a node in the current expression tree."}
    node = nodes[0]
    if node['type'] == 'query':
        return result
    title = "Sub-expression: " + node['formula']
    if not node['columns']:
        return {'title': title, 'message': "This Boolean sub-expression needs the surrounding query's bindings."}
    query = "{" + ",".join(node['columns']) + " | " + node['formula'] + "}"
    try:
        selected = run_drc_submission(query, selected_db)
    except ValueError as error:
        return {'title': title, 'message': "Standalone evaluation unavailable: " + str(error)}
    except (TypeError, sqlite3.Error) as error:
        return {'title': title, 'message': "Unable to evaluate this sub-expression: " + str(error)}
    selected['title'] = title
    return selected


@callback(
    Output('drc-selection', 'data'),
    Input('drc-result', 'data'),
    Input('drc-graph', 'tapNodeData'),
    State('drc-db-dropdown', 'value'),
)
def select_drc_node(result, node_data, selected_db):
    if dash.ctx.triggered_id != 'drc-graph' or not node_data:
        return result
    return inspect_drc_node(result, node_data['id'], selected_db)


def render_drc_results(selection, page):
    hidden = {'display': 'none'}
    shown = {'display': 'inline-block'}
    if not selection:
        return "Submit a DRC query to see results.", 0, hidden, hidden, True, True
    if 'message' in selection:
        return html.Div([html.H4(selection.get('title', "Node information")),
                         html.P(selection['message'])]), 0, hidden, hidden, True, True
    rows = selection['rows']
    last_page = max(0, (len(rows) - 1) // PAGE_SIZE)
    page = max(0, min(page, last_page))
    start = page * PAGE_SIZE
    panel = html.Div([
        html.Small(selection['title'], className='node-caption')
        if selection['title'] != "Query result" else None,
        html.P(f"Rows {start + 1}-{min(start + PAGE_SIZE, len(rows))} of {len(rows)}")
        if len(rows) > PAGE_SIZE else None,
        html.P("No rows returned.") if not rows else None,
        html.Table([
            html.Thead(html.Tr([html.Th(column) for column in selection['columns']])),
            html.Tbody([html.Tr([html.Td(value) for value in row])
                        for row in rows[start:start + PAGE_SIZE]]),
        ], className='classic-table'),
    ])
    style = shown if last_page else hidden
    return panel, page, style, style, page == 0, page == last_page


@callback(
    Output('drc-results-panel', 'children'),
    Output('drc-current-page', 'data'),
    Output('drc-prev-page-btn', 'style'),
    Output('drc-next-page-btn', 'style'),
    Output('drc-prev-page-btn', 'disabled'),
    Output('drc-next-page-btn', 'disabled'),
    Input('drc-selection', 'data'),
    Input('drc-prev-page-btn', 'n_clicks'),
    Input('drc-next-page-btn', 'n_clicks'),
    State('drc-current-page', 'data'),
)
def paginate_drc_results(selection, previous_clicks, next_clicks, page):
    trigger = dash.ctx.triggered_id
    if trigger == 'drc-next-page-btn':
        page = (page or 0) + 1
    elif trigger == 'drc-prev-page-btn':
        page = (page or 0) - 1
    else:
        page = 0
    return render_drc_results(selection, page)


@callback(
    Output('drc-translations', 'children'),
    Input('drc-result', 'data'),
    Input('drc-selection', 'data'),
)
def show_drc_translations(result, selection):
    if not result:
        return []
    database = os.path.basename(result['database'])
    selected_sql = selection.get('sql') if selection else result['sql']
    selected_link = None
    if selection and selection.get('title') != 'Query result' and 'dlog' in selection:
        selected_link = html.A(
            "Open selected node in DLOG", id='drc-open-dlog',
            href='/datalog?' + urlencode({'db': os.path.basename(selection['database']),
                                         'query': selection['dlog']}),
            target='_blank', rel='noopener noreferrer', className='button',
        )
    return html.Details([
        html.Summary("Translations and SQL"),
        selected_link,
        html.A("Open full query in DLOG", id='drc-full-query-dlog',
               href='/datalog?' + urlencode({'db': database, 'query': result['dlog']}),
               target='_blank', rel='noopener noreferrer', className='button'),
        html.A("Open in RA", id='drc-open-ra',
               href='/raviz?' + urlencode({'db': database, 'query': result['ra']}),
               target='_blank', rel='noopener noreferrer', className='button'),
        html.Details([html.Summary("DLOG"), html.Pre(result['dlog'], className='sql-query')]),
        html.Details([html.Summary("Relational algebra"), html.Pre(result['ra'], className='sql-query')]),
        html.Details([html.Summary("SQL for selected result"),
                      html.Pre(selected_sql, className='sql-query') if selected_sql
                      else html.P("SQL is unavailable for this node.")]),
    ], className='sidebar-section', open=True)


clientside_callback(
    """
    function(elements) {
        window.initializeWorkspaceDividers();
        return null;
    }
    """,
    Output('drc-resize-ready', 'data'),
    Input('drc-graph', 'elements'),
)


@callback(
    Output('drc-schema-info', 'children'),
    [Input('drc-db-dropdown', 'value')]
)
def display_drc_schema_info(selected_db):
    if not selected_db:
        return "Select a database to see schema information"

    db = SQLite3()
    try:
        if selected_db not in {option['value'] for option in get_db_files()}:
            raise ValueError("Please select an available database.")
        db.open(selected_db)
        tables = db.relations

        schema_info = {}
        for table in tables:
            attrs = db.getAttributes(table)
            domains = db.getDomains(table)
            attrs_info = []
            for i, attr in enumerate(attrs):
                domain = domains[i]
                attrs_info.append({'attribute': attr, 'domain': domain})
            schema_info[table] = attrs_info

        schema_elements = []
        for rname, details in schema_info.items():
            schema_elements.append(
                html.Details([
                    html.Summary(rname),
                    html.Table(className='classic-table', children=[
                        html.Thead(
                            html.Tr([html.Th("Column"), html.Th("Type")])),
                        html.Tbody([html.Tr([html.Td(detail['attribute']), html.Td(
                            detail['domain'])]) for detail in details])
                    ])
                ])
            )

        return schema_elements

    except (ValueError, sqlite3.Error) as e:
        return f"Error retrieving schema: {str(e)}"
    finally:
        if db.conn is not None:
            db.close()


@callback(
    Output("drc-db-name-header", "children"),
    [Input("drc-db-dropdown", "value")],
    prevent_initial_call=True
)
def update_drc_db_name(selected_db):
    if selected_db:
        return f"Database: {os.path.basename(selected_db)}"
    return ""


@callback(
    Output('drc-graph', 'className'),
    Output('drc-fullscreen-checklist-overlay', 'className'),
    [Input('drc-fullscreen-checklist', 'value')],
    prevent_initial_call=False
)
def toggle_fullscreen_drc(fullscreen_value):
    return fullscreen_classes(fullscreen_value)


@callback(
    Output('drc-modal-docs', 'style'),
    [Input('drc-open-docs', 'n_clicks'),
     Input('drc-close-docs-btn', 'n_clicks')],
    prevent_initial_call=True
)
def toggle_docs_modal_drc(open_clicks, close_clicks):
    ctx = dash.callback_context
    if not ctx.triggered:
        return {'display': 'none'}
    button_id = ctx.triggered[0]['prop_id'].split('.')[0]
    if button_id == 'drc-open-docs':
        return {'display': 'flex'}
    else:
        return {'display': 'none'}


@callback(
    Output('drc-docs-body', 'children'),
    [Input('drc-open-docs', 'n_clicks')],
    prevent_initial_call=True
)
def load_docs_drc(_):
    return dcc.Markdown(get_md_file_content('DRCinstructions.md'))


@callback(
    Output('drc-modal-queries', 'style'),
    [Input('drc-open-queries', 'n_clicks'),
     Input('drc-close-queries-btn', 'n_clicks')],
    prevent_initial_call=True
)
def toggle_queries_modal_drc(open_clicks, close_clicks):
    ctx = dash.callback_context
    if not ctx.triggered:
        return {'display': 'none'}
    button_id = ctx.triggered[0]['prop_id'].split('.')[0]
    if button_id == 'drc-open-queries':
        return {'display': 'flex'}
    else:
        return {'display': 'none'}


@callback(
    Output('drc-queries-body', 'children'),
    [Input('drc-open-queries', 'n_clicks')],
    prevent_initial_call=True
)
def load_queries_drc(_):
    examples = [html.P("Select movies2.db, then click a code block to insert it and close this panel.")]
    for index, (title, query) in enumerate(DRC_EXAMPLES):
        examples.extend([
            html.H4(title),
            html.Pre(query, id={'type': 'drc-example', 'index': index},
                     n_clicks=0, className='query-block'),
        ])
    return examples


@callback(
    Output('drc-query-input', 'value', allow_duplicate=True),
    Input({'type': 'drc-example', 'index': ALL}, 'n_clicks'),
    prevent_initial_call=True,
)
def use_drc_example(clicks):
    triggered = dash.ctx.triggered_id
    if not isinstance(triggered, dict) or not any(clicks):
        return no_update
    return DRC_EXAMPLES[triggered['index']][1]
