"""AI-facing repository engineering tool contracts."""

TOOL_SCHEMAS = {'code_search': {'name': 'code_search',
                 'description': 'Search the indexed repository codebase for relevant '
                                'files, symbols, functions, classes, or code patterns.',
                 'parameters': {'type': 'object',
                                'properties': {'repository_id': {'type': 'integer',
                                                                 'description': 'Repository '
                                                                                'ID to '
                                                                                'search.'},
                                               'query': {'type': 'string',
                                                         'description': 'Natural-language '
                                                                        'or code '
                                                                        'search '
                                                                        'query.'},
                                               'limit': {'type': 'integer',
                                                         'description': 'Maximum '
                                                                        'number of '
                                                                        'results.',
                                                         'default': 5,
                                                         'minimum': 1,
                                                         'maximum': 50}},
                                'required': ['repository_id', 'query'],
                                'additionalProperties': False}},
 'repository_inspection': {'name': 'repository_inspection',
                           'description': 'Inspect repository metadata, structure, '
                                          'status, workspace information, and indexed '
                                          'code statistics.',
                           'parameters': {'type': 'object',
                                          'properties': {'repository_id': {'type': 'integer',
                                                                           'description': 'Repository '
                                                                                          'ID '
                                                                                          'to '
                                                                                          'inspect.'}},
                                          'required': ['repository_id'],
                                          'additionalProperties': False}},
 'file_inspection': {'name': 'file_inspection',
                     'description': 'Inspect the contents and metadata of a specific '
                                    'file inside the repository.',
                     'parameters': {'type': 'object',
                                    'properties': {'repository_id': {'type': 'integer',
                                                                     'description': 'Repository '
                                                                                    'ID.'},
                                                   'path': {'type': 'string',
                                                            'description': 'Relative '
                                                                           'path of '
                                                                           'the '
                                                                           'file.'}},
                                    'required': ['repository_id', 'path'],
                                    'additionalProperties': False}},
 'symbol_inspection': {'name': 'symbol_inspection',
                       'description': 'Inspect a specific function, class, method, or '
                                      'other code symbol inside the repository.',
                       'parameters': {'type': 'object',
                                      'properties': {'repository_id': {'type': 'integer',
                                                                       'description': 'Repository '
                                                                                      'ID.'},
                                                     'symbol_name': {'type': 'string',
                                                                     'description': 'Symbol '
                                                                                    'name '
                                                                                    'to '
                                                                                    'inspect.'},
                                                     'file_path': {'type': 'string',
                                                                   'description': 'Optional '
                                                                                  'file '
                                                                                  'path '
                                                                                  'containing '
                                                                                  'the '
                                                                                  'symbol.'}},
                                      'required': ['repository_id', 'symbol_name'],
                                      'additionalProperties': False}},
 'test_generation': {'name': 'test_generation',
                     'description': 'Generate automated test context for repository '
                                    'code based on the requested functionality.',
                     'parameters': {'type': 'object',
                                    'properties': {'repository_id': {'type': 'integer',
                                                                     'description': 'Repository '
                                                                                    'ID.'},
                                                   'target': {'type': 'string',
                                                              'description': 'Function, '
                                                                             'class, '
                                                                             'file, or '
                                                                             'feature '
                                                                             'for '
                                                                             'which '
                                                                             'tests '
                                                                             'should '
                                                                             'be '
                                                                             'generated.'}},
                                    'required': ['repository_id', 'target'],
                                    'additionalProperties': False}},
 'bug_analysis': {'name': 'bug_analysis',
                  'description': 'Analyze repository code for potential bugs, '
                                 'failures, exceptions, or incorrect behavior.',
                  'parameters': {'type': 'object',
                                 'properties': {'repository_id': {'type': 'integer',
                                                                  'description': 'Repository '
                                                                                 'ID.'},
                                                'bug_description': {'type': 'string',
                                                                    'description': 'File, '
                                                                                   'function, '
                                                                                   'class, '
                                                                                   'error, '
                                                                                   'or '
                                                                                   'behavior '
                                                                                   'to '
                                                                                   'analyze.'},
                                                'limit': {'type': 'integer',
                                                          'description': 'Maximum '
                                                                         'repository '
                                                                         'search '
                                                                         'results.',
                                                          'default': 5,
                                                          'minimum': 1,
                                                          'maximum': 50}},
                                 'required': ['repository_id', 'bug_description'],
                                 'additionalProperties': False}},
 'code_explanation': {'name': 'code_explanation',
                      'description': 'Explain repository code, architecture, logic, '
                                     'dependencies, or execution flow.',
                      'parameters': {'type': 'object',
                                     'properties': {'repository_id': {'type': 'integer',
                                                                      'description': 'Repository '
                                                                                     'ID.'},
                                                    'symbol_name': {'type': 'string',
                                                                    'description': 'Code '
                                                                                   'element, '
                                                                                   'file, '
                                                                                   'symbol, '
                                                                                   'or '
                                                                                   'architectural '
                                                                                   'component '
                                                                                   'to '
                                                                                   'explain.'}},
                                     'required': ['repository_id', 'symbol_name'],
                                     'additionalProperties': False}},
 'code_modification': {'name': 'code_modification',
                       'description': 'Safely inspect repository code and prepare a '
                                      'proposed modification for authenticated user '
                                      'approval. The AI can inspect context and '
                                      'prepare proposals only. Applying and rolling '
                                      'back require separate authenticated actions.',
                       'parameters': {'type': 'object',
                                      'properties': {'repository_id': {'type': 'integer',
                                                                       'description': 'Repository '
                                                                                      'ID.'},
                                                     'modification_request': {'type': 'string',
                                                                              'description': 'Normalized '
                                                                                             'natural-language '
                                                                                             'description '
                                                                                             'of '
                                                                                             'the '
                                                                                             'requested '
                                                                                             'code '
                                                                                             'change.'},
                                                     'limit': {'type': 'integer',
                                                               'description': 'Maximum '
                                                                              'number '
                                                                              'of '
                                                                              'repository '
                                                                              'search '
                                                                              'results '
                                                                              'used '
                                                                              'when '
                                                                              'building '
                                                                              'modification '
                                                                              'context.',
                                                               'default': 5,
                                                               'minimum': 1,
                                                               'maximum': 50},
                                                     'operation': {'type': 'string',
                                                                   'enum': ['context',
                                                                            'prepare'],
                                                                   'description': 'Use '
                                                                                  'context '
                                                                                  'to '
                                                                                  'inspect '
                                                                                  'repository '
                                                                                  'code. '
                                                                                  'Use '
                                                                                  'prepare '
                                                                                  'explicitly '
                                                                                  'to '
                                                                                  'create '
                                                                                  'a '
                                                                                  'proposal. '
                                                                                  'Prepare '
                                                                                  'requires '
                                                                                  'file_path '
                                                                                  'and '
                                                                                  'proposed_content. '
                                                                                  'Applying '
                                                                                  'and '
                                                                                  'rolling '
                                                                                  'back '
                                                                                  'are '
                                                                                  'prohibited.',
                                                                   'default': 'context'},
                                                     'file_path': {'type': 'string',
                                                                   'description': 'Repository-relative '
                                                                                  'path '
                                                                                  'of '
                                                                                  'the '
                                                                                  'file '
                                                                                  'being '
                                                                                  'modified. '
                                                                                  'Used '
                                                                                  'when '
                                                                                  'preparing '
                                                                                  'a '
                                                                                  'proposal.'},
                                                     'proposed_content': {'type': 'string',
                                                                          'description': 'Complete '
                                                                                         'proposed '
                                                                                         'file '
                                                                                         'content '
                                                                                         'when '
                                                                                         'preparing '
                                                                                         'a '
                                                                                         'modification '
                                                                                         'proposal.'}},
                                      'required': ['repository_id',
                                                   'modification_request'],
                                      'additionalProperties': False}},
 'test_execution': {'name': 'test_execution',
                    'description': "Execute tests only in the selected repository's "
                                   'registered workspace, inside an isolated sandbox. '
                                   'The AI supplies a repository ID, never a '
                                   'filesystem path.',
                    'parameters': {'type': 'object',
                                   'properties': {'repository_id': {'type': 'integer',
                                                                    'description': 'Registered '
                                                                                   'repository '
                                                                                   'ID '
                                                                                   'whose '
                                                                                   'workspace '
                                                                                   'should '
                                                                                   'be '
                                                                                   'tested.'},
                                                  'test_target': {'type': 'string',
                                                                  'description': 'Optional '
                                                                                 'repository-relative '
                                                                                 'pytest '
                                                                                 'file, '
                                                                                 'directory, '
                                                                                 'or '
                                                                                 'node '
                                                                                 'ID.'}},
                                   'required': ['repository_id'],
                                   'additionalProperties': False}}}


# Explicit operation guidance for AI tool selection.
_modification_parameters = TOOL_SCHEMAS[
    "code_modification"
]["parameters"]

_modification_properties = _modification_parameters["properties"]

_modification_properties["operation"]["description"] = (
    "Always explicitly select context or prepare. "
    "Context is read-only and must omit file_path and "
    "proposed_content. Prepare requires both file_path "
    "and complete proposed_content. Preparing a proposal "
    "never applies changes. Human approval is mandatory."
)

_modification_properties["operation"].pop("default", None)

_modification_properties["proposed_content"]["description"] = (
    "Complete replacement file content, including all unchanged "
    "code. Required for operation=prepare. Forbidden for "
    "operation=context. Never provide a partial snippet, "
    "unified diff, or placeholder."
)
