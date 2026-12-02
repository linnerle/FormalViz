import dash
from dash import Dash, html, dcc, Input, Output
from argparse import ArgumentParser

app = Dash(
    __name__,
    use_pages=True
)

NAV_ITEMS = [
    ('nav-home', '/', 'app-brand'),
    ('nav-drc', '/drc', 'app-nav-link'),
    ('nav-dlog', '/datalog', 'app-nav-link'),
    ('nav-ra', '/raviz', 'app-nav-link'),
    ('nav-lambda', '/lambda', 'app-nav-link app-nav-lambda'),
]


app.layout = html.Div([
    dcc.Location(id="url"),

    html.Header(className="header", children=[
        html.Nav([
            html.A([
                html.Span("FV", className='app-brand-mark', **{'aria-hidden': 'true'}),
                html.Span("FormalViz"),
            ], href='/', id='nav-home', className='app-brand',
               **{'aria-label': 'FormalViz home'}),
            html.Div([
                html.Div([
                    html.Span("Database query pipeline", className='app-nav-label'),
                    html.Div([
                        html.A("DRC", href='/drc', id='nav-drc', className='app-nav-link',
                               title='Domain Relational Calculus'),
                        html.Span("→", className='app-nav-arrow', **{'aria-hidden': 'true'}),
                        html.A("DLOG", href='/datalog', id='nav-dlog', className='app-nav-link',
                               title='Datalog'),
                        html.Span("→", className='app-nav-arrow', **{'aria-hidden': 'true'}),
                        html.A("RA", href='/raviz', id='nav-ra', className='app-nav-link',
                               title='Relational Algebra'),
                    ], className='app-nav-links'),
                ], id='nav-database-group', className='app-nav-group', role='group',
                   **{'aria-label': 'Database query pipeline'}),
                html.Div([
                    html.Span("Standalone workspace", className='app-nav-label'),
                    html.A("Lambda Calculus", href='/lambda', id='nav-lambda',
                           className='app-nav-link app-nav-lambda'),
                ], id='nav-lambda-group', className='app-nav-group app-nav-separate',
                   role='group', **{'aria-label': 'Standalone workspace'}),
            ], className='app-nav-tools'),
        ], className='app-navigation', **{'aria-label': 'Main navigation'}),
    ]),

    dash.page_container
])


@app.callback(
    [Output(nav_id, prop) for nav_id, _, _ in NAV_ITEMS
     for prop in ('className', 'aria-current')],
    Input("url", "pathname"),
)
def sync_navigation(pathname):
    return [
        value for _, route, base_class in NAV_ITEMS
        for value in (base_class + (' is-active' if pathname == route else ''),
                      'page' if pathname == route else None)
    ]


if __name__ == "__main__":
    parser = ArgumentParser(
        prog='Multi-Engine Dashboard',
        description='Dashboard supporting RAP and Lambda engines'
    )
    parser.add_argument('--hostname', default='localhost')
    parser.add_argument('--port', default='8050')
    args = parser.parse_args()

    app.run(debug=False, host=args.hostname, port=int(args.port))
