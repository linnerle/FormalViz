import dash
from dash import html, dcc

dash.register_page(__name__, path='/', name='Home', order=0)


layout = html.Main([
    html.Div([
        html.Section([
            html.Div([
                html.P("AN INTERACTIVE LEARNING WORKSPACE", className='home-eyebrow'),
                html.H1(["Formal ideas.", html.Br(), html.Span("Visible steps.")]),
                html.P(
                    "Turn expressions into something you can explore. Follow a database "
                    "query across three connected languages, or step into the separate "
                    "world of Lambda Calculus.",
                    className='home-intro',
                ),
                html.Div([
                    html.A("Explore the query pipeline", href='#database-pipeline',
                           className='home-primary-link'),
                    dcc.Link("Explore Lambda Calculus", href='/lambda', className='home-text-link'),
                ], className='home-hero-actions'),
            ]),
            html.Div([
                html.P("ONE CONNECTED DATABASE WORKFLOW", className='home-eyebrow'),
                html.Div([
                    html.Span("DRC"), html.Span("→", className='home-flow-arrow'),
                    html.Span("DLOG"), html.Span("→", className='home-flow-arrow'),
                    html.Span("RA"),
                ], className='home-hero-flow', **{'aria-label': 'DRC to Datalog to Relational Algebra'}),
                html.Div([
                    html.Span("Logic"),
                    html.Span("Rules"),
                    html.Span("Operations"),
                ], className='home-flow-captions'),
                html.Div([
                    html.Span("SQL", className='home-sql-badge'),
                    html.Span("Execute against SQLite. Inspect the results."),
                ], className='home-execution'),
                html.P("Different representations. The same query.",
                       className='home-preview-caption'),
            ], className='home-path-preview'),
        ], className='home-hero'),
        html.Section([
            html.Div([
                html.Div([
                    html.P("01 / DATABASE QUERIES", className='home-eyebrow'),
                    html.H2("One query. Three perspectives."),
                ]),
                html.Span("DRC → DLOG → RA → SQL", className='home-pipeline-badge'),
            ], className='home-section-heading'),
            html.P(
                "Start with a logical formula and translate it into rules, then relational "
                "operations. You can also enter any stage directly. Along the way, explore "
                "trees, intermediate results, and the data behind each expression.",
                className='home-section-intro',
            ),
            html.Div([
                html.Article([
                    dcc.Link([
                        html.Div([html.Span("01", className='home-stage-number'),
                                  html.Span("FORMULATE", className='home-stage-action')],
                                 className='home-stage-top'),
                        html.H3("DRC"),
                        html.P("Domain Relational Calculus", className='home-language-name'),
                        html.P("Describe what the answer must satisfy using logic and quantifiers.",
                               className='home-tool-description'),
                        html.Code("{A | actors(A)}", className='home-code'),
                        html.Span("Open DRC →", className='home-card-cta'),
                    ], href='/drc', id='home-open-drc', className='home-stage-link'),
                    html.Span("→", className='home-stage-connector', **{'aria-hidden': 'true'}),
                ], className='home-stage'),
                html.Article([
                    dcc.Link([
                        html.Div([html.Span("02", className='home-stage-number'),
                                  html.Span("DERIVE", className='home-stage-action')],
                                 className='home-stage-top'),
                        html.H3("DLOG"),
                        html.P("Datalog", className='home-language-name'),
                        html.P("Express the same query as rules and explore predicate dependencies.",
                               className='home-tool-description'),
                        html.Code("answer(A) :- actors(A). $", className='home-code'),
                        html.Span("Open DLOG →", className='home-card-cta'),
                    ], href='/datalog', id='home-open-dlog', className='home-stage-link'),
                    html.Span("→", className='home-stage-connector', **{'aria-hidden': 'true'}),
                ], className='home-stage'),
                html.Article([
                    dcc.Link([
                        html.Div([html.Span("03", className='home-stage-number'),
                                  html.Span("EXECUTE", className='home-stage-action')],
                                 className='home-stage-top'),
                        html.H3("RA"),
                        html.P("Relational Algebra", className='home-language-name'),
                        html.P("Build relational operations, inspect their trees, and execute via SQL.",
                               className='home-tool-description'),
                        html.Code("project[ANAME](actors);", className='home-code'),
                        html.Span("Open RA →", className='home-card-cta'),
                    ], href='/raviz', id='home-open-ra', className='home-stage-link'),
                ], className='home-stage'),
            ], className='home-stages', id='home-database-tools'),
            html.Div([
                html.P("Examples shown use movies2.db. Local Ollama support in DRC is optional; "
                       "manual queries always work."),
                dcc.Link("Start with DRC →", href='/drc', className='home-text-link'),
            ], className='home-pipeline-footer'),
        ], id='database-pipeline', className='home-pipeline-section',
           **{'aria-label': 'Database query pipeline'}),
        html.Section([
            html.Div("λ", className='home-lambda-mark', **{'aria-hidden': 'true'}),
            html.Div([
                html.P("02 / STANDALONE WORKSPACE", className='home-eyebrow'),
                html.H2("Lambda Calculus"),
                html.P("Explore function application and reduction, one step at a time. "
                       "This workspace is independent of the database query pipeline.",
                       className='home-tool-description'),
            ]),
            dcc.Link("Open Lambda Calculus →", href='/lambda', id='home-open-lambda',
                     className='home-lambda-link'),
        ], id='home-lambda-workspace', className='home-lambda-section',
           **{'aria-label': 'Standalone Lambda Calculus workspace'}),
        html.Footer("Explore the structure. Inspect each step. Understand the result.",
                    className='home-footer'),
    ], id='home-container'),
], className='home-page')
