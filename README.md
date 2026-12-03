# Formal Languages Visualizer
A tool built to help students visualize Formal Languages, with processors for Domain Relational Calculus (DRC), Datalog, Relational Algebra, and Lambda Calculus.

The home page and navigation group DRC -> DLOG -> RA as a connected database
query pipeline. Lambda Calculus is a separate, standalone workspace. Each
database language can also be opened directly.
All four tools share interface fonts, monospace query editors, controls,
dialogs, keyboard focus indicators and panel styling while retaining their
existing colors and split-panel layouts. Input, tree, results and schema panels
use a shared card treatment with subtle borders, rounded corners and shadows.
Submit has a raised blue button treatment; results tables have white,
blue-outlined monospace column headings, clean row separators and a single
rounded frame. Wide/tall results scroll
inside their panel without displacing pagination or the legend. Neutral dotted
resize grips use the same slim gutter between tree/results and workspace/sidebar.
Drag a grip, or focus it and use
Left/Right arrows (Shift for larger steps); Home/End reach the panel size limits.
Use the Query inputs (or Expression input) heading to collapse and reopen the
input area without losing its contents, leaving more room for the tree and results.
When the workspace is taller than the window, scroll the page to reach the
query controls and the tree and results below them.

### Shared interface styling

Edit the **Shared Tool Workspace** section in `assets/style.css` to change a
component across every tool. `.tool-workspace` defines the common colors,
panel/control corners, shadows and resize dimensions. Pages use the same
classes for inputs, actions, graph panels, results, sidebars, schema tables,
dialogs and legends. Database workspaces use the same default workspace/sidebar
and tree/results splits; language-specific controls remain separate.
Avoid per-page ID selectors or inline presentation overrides
for shared components. Inline styles that show/hide callback-controlled
elements are intentional.
Graphs pass an empty `style` dictionary to suppress Cytoscape's default
600px inline dimensions; their geometry, including fullscreen, lives in CSS.

`ui_components.py` supplies the common Cytoscape node/edge/selection styles
and legend markup. Language-specific graph shapes, colors and sizing remain
explicit variants. `assets/script.js` binds the same pointer/keyboard resize
behavior to every workspace, including Lambda Calculus.

[Try out the hosted program here.](http://tinman.cs.gsu.edu:5021/)

## Running it locally

To run the program locally, Python and Sqlite3 needs to be installed on your local machine.

1. Clone the repository 

    ```bash
    git clone https://github.com/linnerlek/FormalViz.git 
    ```

2. Navigate to the folder

    ```bash
    cd FormalViz
    ```

3. Install the required packages

    ```bash
    pip install -r requirements.txt
    ```

4. Run the program

    ```bash
    python app.py --hostname <optional-host> --port <optional-port>
    ```

    - By default the program runs at `localhost:8050`
    <br>

5. Add your `Sqlite3` database to `databases/`

    - The program comes with sample databases ready for testing.
    <br>

6. Write queries and visualize the data

    - Pre-written queries for the sample databases are available in the sidebar (Examples). 
    - To add your own queries to the docs navigate to `assets/` and add the queries in the relevant file (`RAqueries.md`, `Datalogqueries.md`, or `Lambdaqueries.md`).

## DRC backend

The backend uses the existing DLOG and RAP processors:
DRC -> nonrecursive DLOG -> relational algebra -> SQLite SQL.
It checks relation names, arities, argument/comparison types, quantifier scope,
free variables, and range restriction before translation or execution.

```python
from DRC.DRC import process_drc_query

result = process_drc_query(
    "{A | actors(A) and not exists[M](acts(M,A) and not movies(M,'Kurosawa'))}",
    "databases/movies2.db",
)
print(result["columns"], result["rows"])
print(result["dlog"])
print(result["ra"])
print(result["sql"])
```

`convert_drc_query_to_dlog(query, db_path)` and
`convert_drc_query_to_ra(query, db_path)` translate without executing a query.
`semantic_checks(tree, db)` returns `"OK"` or an explanatory error; the
translation/execution entry points raise errors for invalid input.

Supported notation:

- `{X,Y | formula}`, relation atoms, comparisons (`=`, `<>`, `<`, `<=`, `>`, `>=`),
  `and`, `or`, `not`, `exists[X](formula)`, and `forall[X](formula)`.
- Implication uses `->`; universal implication is lowered to guarded
  counterexample negation. Precedence is `not`, `and`, `or`, then `->`.
- Variables are case-sensitive; relation names and keywords are case-insensitive.
  Quantifier shadowing is scoped, not a global variable binding.
- Strings use single quotes, with doubled apostrophes (`'O''Brien'`). Signed
  integers, zero, and decimals are supported.

The supported safety fragment requires every output, quantified, comparison,
and negated free variable to be bounded by positive relational atoms in its
conjunction/scope. Disjunctions must have the same **set** of free variables.
Negation cannot introduce bindings; quantified variables cannot escape their
scope. Comparisons only filter existing bindings: equality-only domain
construction such as `{X | X = 1}` is not supported. Output lists must be
nonempty and contain distinct variables. Translation preserves original
variable names where the target notation permits them, disambiguates scoped or
case-only collisions, and gives intermediate predicates descriptive `drc_...`
names. Hidden RA columns retain their source relation/column names.

Translation simplifies each generated representation rather than mirroring
every DRC node with a helper. Conjunctions, filters and positive existential
variables share a DLOG rule body; helpers are retained for complex negation
and internal disjunctions. Top-level disjunctions become answer rules directly.
Generated RA combines nested projections/selections and hoists or removes
renames where join-key equality and positional set operations permit it.
Constant filters use readable source columns when the RA notation allows them.
Output names/order, duplicate elimination and full-tuple negation are preserved.
The paper's Kurosawa query translates to two DLOG rules and at most 15 RA nodes,
down from four rules and 25 nodes. These are conservative logical rewrites, not
a cost-based optimizer or a claim of globally minimal trees. Manually entered
RA and the original DRC formula tree are not rewritten.

Execution follows RAP's existing case-insensitive string-selection behavior.
The DRC interface at `/drc` submits to this same validated backend. It displays
the expression tree, paginated results, inspectable standalone sub-expressions,
and DLOG/RA translations. Translation links and SQL are in the sidebar rather
than above the results; selected DRC and Datalog nodes have their own links.
The RA sidebar shows SQL for the selected node.
Translation links carry the database and expression into the selected
visualizer. Click an example code block to insert its query into the DRC field.

## Optional local natural-language generation

The DRC page can generate candidates with [Ollama](https://ollama.com/).
Manual entry and the translation/execution APIs do not require Ollama.

1. Install Ollama and a local model. The default is `gemma4:e4b`:
   ```bash
   ollama pull gemma4:e4b
   ```
2. Start the local service at `127.0.0.1:11434` (or use the Ollama desktop app):
   ```bash
   OLLAMA_NO_CLOUD=1 ollama serve
   ```
3. Run FormalViz normally. To choose another installed local model, set its
   exact tag when starting the app:
   ```bash
   OLLAMA_MODEL=qwen3:4b python app.py
   ```
   Pull the chosen tag first with `ollama pull`. This is a configuration
   example, not a model recommendation. With the original v1 generation prompt,
   the local 14-question benchmark
   (two warm repetitions), all five tested sub-2B models produced zero
   accepted candidates. `qwen3:4b` answered 8/28 correctly and `gemma4:e4b`
   answered 13/28 correctly; both also produced accepted but incorrect
   interpretations. Those measurements predate the revised generation
   guidance and response constraints; see the current measurements below.
   Safety validation does not establish English intent. Benchmark on your
   deployment hardware and review generated queries before use.
4. Select a database, enter an English question, and click **Generate candidate
   DRC with Ollama**. Review the accepted expression, then click **Submit**.

Accidental line breaks, tabs, repeated spaces and pasted whitespace in English
questions are collapsed to single spaces before generation. Formatting-only
changes therefore send the same request to the model. Generated DRC and its
string literals are not rewritten by this normalization.

If Ollama or the selected model is missing, generation is grayed out and
**Optional AI: local setup** appears with step-by-step instructions. Hover over
the generation button for installation commands. After installing/starting
Ollama, click **Check setup** to enable generation without restarting FormalViz.
The setup panel disappears automatically when the configured model is ready.
Manual DRC submission always remains available; no model or network service is
required.

Generation sends the question and schema (relation names, ordered column names,
and normalized types), not database rows, to the loopback Ollama service.
Cloud-backed models, HTTP redirects, and HTTP proxies are not used. No model is
downloaded automatically. Model storage, memory requirements and generation
speed depend on the selected model and machine.

`DRC.Ollama.generate_drc_candidate(question, db_path)` checks candidates through
the existing DRC parser, schema/type/scope/safety checks, DLOG checks and RA/SQL
translation without executing them. The generator provides explicit DRC
grammar and worked examples on a separate teaching schema, emphasizing
positional arities, quantifying unused columns, requested output order and
the different meanings of "some", "only" and "every". It also supplies valid
full-tuple and first-column projection examples built from the selected
schema, without reading any rows. Repairs retain the original schema/request
and only the most recent rejected candidate, rather than accumulating bad
answers. The response schema constrains query strings to braced scalar-variable
notation and prevents tuple-style field access, while allowing decimals and
punctuation inside quoted literals. These lexical constraints do not enforce
the complete grammar, scope or meaning; the backend remains authoritative.

Unsupported or unclear requests can produce an explicit error instead of
a misleading substitute query (for example, counting or sorting). Rejected
candidates receive detailed backend feedback for at most three attempts:
arity errors identify the expected column order, and scope errors name
unquantified variables. The initial request uses temperature 0; repair
attempts use 0.2 to permit alternative repairs.
No automatic query rewriting drops conditions or adds output variables.
There is a 120-second timeout per Ollama
request. If generation fails, the UI shows an error, preserves the existing DRC
input, and clears old results; an invalid candidate is never inserted as an
accepted query. Missing models or an unavailable service do not affect manual
entry.

Validation guarantees acceptance only within the supported formal fragment,
**not** that generation always succeeds or faithfully captures the English
request. Review the candidate and results for intent. Submit always validates
again, including after edits or a database change.

Run the backend and frontend callback regression tests (no external service required):

```bash
python3 -m unittest discover -s tests -v
```

### Benchmarking small local models

The benchmark uses the actual generator, prompt, generation options and
three-attempt validation/repair loop. It compares results against independent
SQL oracles on three synthetic data fixtures per schema, rather than treating
every accepted expression as a correct interpretation. The 14 questions cover
joins, negation, "some"/"only"/"every", vacuous truth, numeric boundaries,
apostrophes and output-column order. The actors full-table query is supplied
as a schema-generated example, so these development cases are not held out.

Install the models to compare, then run from the repository root:

```bash
ollama pull qwen2.5-coder:0.5b
ollama pull qwen3:0.6b
ollama pull qwen2.5-coder:1.5b
ollama pull qwen3:1.7b
python3 -m benchmarks.ollama_drc \
  --models qwen2.5-coder:0.5b qwen3:0.6b qwen2.5-coder:1.5b qwen3:1.7b \
  --repeats 2 --output /tmp/formalviz-ollama-benchmark.json
```

The default model list also includes `gemma3:270m` and `gemma4:e4b`.
All requested tags must be installed before running. Models are
tested sequentially and unloaded after each batch; the app's model setting is
not changed. Avoid other Ollama requests during measurement. Downloads are
excluded. Reports are saved after every query and include cold-query latency,
warm median/p95 including failures, validation attempts, correct/incorrect/
rejected counts, installed model sizes, digests and Ollama loaded-memory
snapshots. Loaded sizes are not whole-server peak RAM or process RSS.
Reports record the prompt version, full prompt, teaching examples and response
format as well as per-attempt generation options. Use `--suite academy` for
ten student/course development questions, or `--suite evaluation` for eight
supplier/part questions with different argument positions and numeric join keys:

```bash
python3 -m benchmarks.ollama_drc --models gemma4:e4b \
  --suite evaluation --repeats 2 --output /tmp/formalviz-ollama-evaluation.json
```

The regression and academy cases were inspected during prompt development.
The supply evaluation was authored after prompt 8 was frozen and was not used
to tune it. Report evaluation measurements separately; after any further tuning
against its failures, that suite becomes development data too. These cases are
not a broad natural-language generalization guarantee.

#### Current generation measurements

On the same local M1 Pro machine and `gemma4:e4b`, with two warm repetitions:

| Prompt / suite | Correct | Accepted wrong | Rejected | Warm median, all outcomes |
|---|---:|---:|---:|---:|
| Original v1 / regression | 13/28 | 2 | 13 | 1.46 s |
| Revised v8 / regression (development) | 26/28 | 0 | 2 | 1.14 s |
| Revised v8 / academy (development) | 6/20 | 2 | 12 | 3.40 s |
| Revised v8 / supply (untouched evaluation) | 9/16 | 0 | 7 | 2.87 s |

The revised regression p95 was 5.00 s; supply evaluation p95 was 8.02 s.
Cold requests took 10.61 s and 12.49 s respectively. The model was not
replaced or downloaded again, and native thinking remains disabled.

The large improvement on the tuned regression set does **not** make this a
reliable general-purpose translator. New-schema generation still fails often;
even formally accepted candidates can have the wrong output columns or intent.
Keep this optional and review every candidate. These figures do not establish
accuracy or latency on a small CPU-only server.

`--max-model-seconds` limits the time spent starting new cases for each model;
an in-flight generation still follows the production request timeouts.

These are finite-fixture, single-client measurements on the machine running
the benchmark, not a proof of semantic correctness or a capacity test for a
different CPU-only server. Repeat on the deployment hardware before choosing
latency targets, concurrency limits or a memory budget. The backend safety
checks remain mandatory regardless of model performance.

## Contact

Reach out to [lklfta1@student.gsu.edu](mailto:lklfta1@student.gsu.edu) if you encounter any problems, or if you have any questions.