from dash import html


UI_FONT = 'Lato, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'

TREE_NODE_STYLE = {
    'label': 'data(label)',
    'text-valign': 'center',
    'text-halign': 'center',
    'width': 'label',
    'height': 'label',
    'font-size': '35px',
    'font-family': UI_FONT,
    'text-wrap': 'none',
    'padding': '20px',
    'text-justification': 'center',
    'min-height': 60,
    'background-color': '#6FB1FC',
    'border-width': 3,
    'border-color': '#0066CC',
    'shape': 'round-rectangle',
    'text-margin-y': 0,
}

TREE_EDGE_STYLE = {
    'line-color': '#778899',
    'width': 3,
    'curve-style': 'bezier',
}

TREE_SELECTED_STYLE = {
    'border-width': 3,
    'border-color': '#FF0019',
    'border-style': 'solid',
}

RELATION_NODE_STYLE = {
    'background-color': '#86B342',
    'border-width': 3,
    'border-color': '#476E23',
    'shape': 'round-rectangle',
}

LOGIC_NODE_STYLE = {
    'background-color': '#FFFFFF',
    'border-width': 2,
    'border-color': '#0071CE',
    'shape': 'ellipse',
    'width': 'label',
    'height': 'label',
    'min-width': 40,
    'min-height': 40,
    'padding': '8px',
    'font-size': '21px',
    'color': '#0071CE',
    'font-weight': 'bold',
    'text-outline-width': 0,
    'text-valign': 'center',
    'text-halign': 'center',
    'text-margin-y': 0,
    'z-index': 10,
}

NEGATION_NODE_STYLE = {
    **LOGIC_NODE_STYLE,
    'border-color': '#C82333',
    'color': '#C82333',
}


def fullscreen_classes(fullscreen_value):
    if fullscreen_value and 'fullscreen' in fullscreen_value:
        return (
            'workspace-graph workspace-graph--fullscreen',
            'fullscreen-control fullscreen-control--fullscreen',
        )
    return 'workspace-graph', 'fullscreen-control'


def tree_legend(identifier, items):
    styles = {
        'operator': TREE_NODE_STYLE,
        'relation': RELATION_NODE_STYLE,
        'selected': {**TREE_SELECTED_STYLE, 'background-color': '#ffffff'},
    }
    return html.Div(
        id=identifier,
        className='tree-legend',
        children=[
            html.Div([
                html.Div(
                    className=f'legend-swatch legend-swatch--{kind}',
                    style={
                        '--swatch-background': styles[kind]['background-color'],
                        '--swatch-border': styles[kind]['border-color'],
                    },
                ),
                html.Span(label),
            ], className='legend-item')
            for kind, label in items
        ],
    )
