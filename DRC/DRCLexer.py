import ply.lex as lex


class DRCLexer:
    tokens = [
        'COMMA', 'BAR',
        'AND', 'OR', 'NOTOP', 'EXISTS', 'FORALL',
        'LPAREN', 'RPAREN', 'LBRACE', 'RBRACE',
        'NAME', 'COMPARISON', 'IMPLIES', 'NUMBER', 'STRING', 'LBRACK', 'RBRACK'
    ]

    t_LPAREN = r'\('
    t_RPAREN = r'\)'
    t_COMMA = r','
    t_BAR = r'\|'
    t_LBRACE = r'\{'
    t_RBRACE = r'\}'
    t_LBRACK = r'\['
    t_RBRACK = r'\]'
    t_COMPARISON = r'<=|>=|<>|=|<|>'
    t_IMPLIES = r'->'

    def t_NAME(self, t):
        r'[A-Za-z_][_A-Za-z0-9]*'
        low = t.value.lower()
        if low == 'and':
            t.type = 'AND'
        elif low == 'or':
            t.type = 'OR'
        elif low == 'not':
            t.type = 'NOTOP'
        elif low == 'exists':
            t.type = 'EXISTS'
        elif low == 'forall':
            t.type = 'FORALL'
        else:
            t.type = 'NAME'
        return t

    def t_NUMBER(self, t):
        r'[-+]?[0-9]+(?:\.[0-9]+)?'
        t.value = float(t.value) if '.' in t.value else int(t.value)
        t.type = 'NUMBER'
        return t

    def t_STRING(self, t):
        r"'(?:[^']|'')*'"
        t.value = t.value[1:-1].replace("''", "'")
        t.type = 'STRING'
        return t

    t_ignore = ' \r\n\t'
    t_ignore_COMMENT = r'\#.*'

    def t_error(self, t):
        raise ValueError(f"Illegal character {t.value[0]!r} at position {t.lexpos}")

    def build(self, **kwargs):
        self.lexer = lex.lex(module=self, **kwargs)
        return self.lexer

# testing it out
# if __name__ == '__main__':
#     data = "{A | actors(A) and (forall M)(acts(M,A) -> movies(M,'Kurosawa'))}"
#     print('Tokenizing sample:')
#     DRCLexer.lexer.input(data)
#     while True:
#         tok = DRCLexer.lexer.token()
#         if not tok:
#             break
#         print(tok)
