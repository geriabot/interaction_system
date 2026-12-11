# Copyright 2026 Rodrigo Pérez-Rodríguez
#
# Licensed under the MIT License. See the LICENSE file of the repository.

"""The interaction system: the orchestrator and the dialogue behaviors (one process,
koch2's mission_executor), the interaction intelligence and the interpretation
server that asks the model its questions (koch2's interpretation_server, in the
namespace `interaction`: /interaction/interpretation/interpret).

The server is configured from the same parameter files (interaction_intelligence's
interpretation_config.py): its routes from the model binding (llm_manager_node's parameters)
and the intelligence's llm_provider, llm_model and routes, its questions and question module
from interaction_intelligence (and interaction_ablations, for the LLM-led baseline), its
templates from prompts.yaml. interpretation:=false starts no server (another one serves the
questions, or the intelligence uses a test double: llm_client_factory).

basic_skills serves the basic skills (/interaction/say, /interaction/listen, /interaction/yesno,
/interaction/extract) for the rest of the robot; yesno and extract say who answers each.

The speech capability (simple_hri) is started apart: main.launch.py starts everything.
"""

import os
import tempfile

import yaml

from ament_index_python.packages import PackageNotFoundError, get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, LogInfo, OpaqueFunction
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

from interaction_intelligence.interpretation_config import (server_environment,
                                                            server_parameters, warmup_of,
                                                            with_routes)

# The questions of the basic skills yes/no and extract to the system's model (the methods of
# LLMDialogClient), for their routes when a model is chosen for them
BASIC_QUESTIONS = {'yesno': 'detect_yes_no', 'extract': 'extract_interest'}
BASIC_ENGINES = ('interaction', 'simple_hri', 'none')


def interpretation_server(context, params_files: list[str]) -> list:
    """The interpretation server of the interaction system, with its parameters written from
    the parameter files (and a log line per warning)."""
    intelligence_dir = get_package_share_directory('interaction_intelligence')
    try:
        ablation = os.path.join(get_package_share_directory('interaction_ablations'),
                                'config', 'interpretation', 'questions.yaml')
    except PackageNotFoundError:
        ablation = ''
    parameters, warnings = server_parameters(
        params_files,
        questions_file=os.path.join(intelligence_dir, 'config', 'interpretation',
                                    'questions.yaml'),
        prompts_file=LaunchConfiguration('prompts_file').perform(context),
        ablation_questions_file=ablation,
        log_dir=LaunchConfiguration('interpretation_log_dir').perform(context))
    messages = [LogInfo(msg=f'[interpretation] {w}') for w in warnings]
    if parameters is None:
        return messages
    server = Node(
        package='koch2',
        executable='interpretation_server',
        name='interpretation_server',
        namespace='interaction',
        output='screen',
        emulate_tty=True,
        parameters=[parameters],
        # An API key given in the parameter files, in the variable that its backend reads
        additional_env=server_environment(params_files),
    )
    nodes = messages + [server]
    # The model loaded into the Ollama server's memory at the start, as the former gateway did
    warmup = warmup_of(params_files)
    if warmup:
        nodes.append(Node(
            package='interaction_intelligence',
            executable='interpretation_warmup',
            name='interpretation_warmup',
            output='screen',
            arguments=['--url', warmup['url'], '--model', warmup['model'],
                       '--num-ctx', str(warmup['num_ctx'])],
        ))
    return nodes


def ollama_override(value: str) -> str:
    """A parameter file that points the model binding (llm_manager_node's ollama.host and
    ollama.port) to 'host[:port]', applied last; '' when no address is given."""
    value = value.strip()
    if not value:
        return ''
    host, sep, port = value.rpartition(':') if value.count(':') == 1 else (value, '', '')
    if sep and (not host or not port.isdigit() or not 0 < int(port) < 65536):
        raise RuntimeError(f"ollama_host must be host[:port], e.g. localhost:11439, not '{value}'")
    ollama = {'host': host, 'port': int(port)} if sep else {'host': value}
    with tempfile.NamedTemporaryFile('w', suffix='_ollama_host.yaml', delete=False) as f:
        yaml.safe_dump({'llm_manager_node': {'ros__parameters': {'ollama': ollama}}}, f)
    return f.name


def basic_routes(context, params: list[str]) -> str:
    """A parameter file that routes the basic skills answered by the system's model to the
    model chosen for them (yesno_model, extract_model), applied last; '' when none is chosen."""
    extra = {}
    for skill, question in BASIC_QUESTIONS.items():
        engine = LaunchConfiguration(skill).perform(context)
        if engine not in BASIC_ENGINES:
            raise RuntimeError(f"{skill}: {', '.join(BASIC_ENGINES)}, not '{engine}'")
        model = LaunchConfiguration(f'{skill}_model').perform(context).strip()
        if engine == 'interaction' and model:
            extra[question] = model
    if not extra:
        return ''
    routes = with_routes(params, extra)
    with tempfile.NamedTemporaryFile('w', suffix='_basic_routes.yaml', delete=False) as f:
        yaml.safe_dump({'interaction_intelligence': {'ros__parameters': {'routes': routes}}}, f)
    return f.name


def launch_setup(context):
    params = [LaunchConfiguration('params_file').perform(context)]
    # When launched from the GUI, DIALOSTACK_GUI_PARAMS points to a YAML generated from the
    # Config Editor, applied last so that its values take precedence
    gui_override = os.environ.get('DIALOSTACK_GUI_PARAMS', '')
    if gui_override and os.path.isfile(gui_override):
        params.append(gui_override)
    # ollama_host, when given, goes last: it takes precedence over the files
    ollama = ollama_override(LaunchConfiguration('ollama_host').perform(context))
    if ollama:
        params.append(ollama)
    # The models chosen for the basic skills answered by the system's model: routes of their
    # questions, after the files
    routes = basic_routes(context, params)
    if routes:
        params.append(routes)

    # Overrides given by the launch arguments (empty: the value of the parameter files)
    language = LaunchConfiguration('language').perform(context)
    intelligence_override = [{'language': language}] if language else []

    mission_executor = Node(
        package='koch2',
        executable='mission_executor',
        output='screen',
        emulate_tty=True,
        arguments=[LaunchConfiguration('config_file')],
        parameters=[LaunchConfiguration('catalog_file').perform(context)] + params,
    )
    intelligence = Node(
        package='interaction_intelligence',
        executable='interaction_intelligence',
        name='interaction_intelligence',
        output='screen',
        parameters=[LaunchConfiguration('prompts_file').perform(context)] + params
        + intelligence_override,
    )
    # The basic skills (say, listen, yes/no, extract) for the rest of the robot
    basic_skills = Node(
        package='interaction_intelligence',
        executable='basic_skills',
        name='basic_skills',
        output='screen',
        parameters=[{'yesno': LaunchConfiguration('yesno').perform(context),
                     'extract': LaunchConfiguration('extract').perform(context)}],
    )
    nodes = [mission_executor, intelligence, basic_skills]
    if LaunchConfiguration('interpretation').perform(context).lower() in ('true', '1', 'yes'):
        nodes += interpretation_server(context, params)
    return nodes


def generate_launch_description():
    pkg_dir = get_package_share_directory('interaction_system')
    intelligence_dir = get_package_share_directory('interaction_intelligence')
    return LaunchDescription([
        DeclareLaunchArgument(
            'params_file',
            default_value=os.path.join(pkg_dir, 'config', 'app_params.yaml'),
            description='Parameters of the nodes (limits, language, LLM binding...)'),
        DeclareLaunchArgument(
            'config_file',
            default_value=os.path.join(pkg_dir, 'config', 'interaction_behaviors_config.yaml'),
            description='koch2 configuration: the orchestrator and the runners'),
        DeclareLaunchArgument(
            'catalog_file',
            default_value=os.path.join(pkg_dir, 'config', 'interaction_orchestrator_params.yaml'),
            description='The catalog of dialogue behaviors and the default limits'),
        DeclareLaunchArgument(
            'prompts_file',
            default_value=os.path.join(intelligence_dir, 'config', 'prompts.yaml'),
            description='Templates of the questions to the LLM (prompts.*)'),
        DeclareLaunchArgument(
            'interpretation', default_value='true',
            description='Start the interpretation server that asks the model the questions of '
                        'the intelligence (false: another one serves them)'),
        DeclareLaunchArgument(
            'interpretation_log_dir', default_value='',
            description="Directory of the interpretation server's call log (empty: none)"),
        DeclareLaunchArgument(
            'language', default_value='',
            description='Language of the conversation for the LLM, e.g. English, Spanish '
                        '(empty: language of the parameter files)'),
        DeclareLaunchArgument(
            'ollama_host', default_value='',
            description='The Ollama of the model binding, as host[:port]: empty keeps the '
                        'parameter files (127.0.0.1:11434, Ollama on this computer); '
                        'localhost:11439 is a GPU server through its SSH tunnel '
                        '(docs/GPU_SERVER.md)'),
        DeclareLaunchArgument(
            'yesno', default_value='interaction',
            description='Who answers /interaction/yesno: interaction (the system\'s model), '
                        'simple_hri (a simple_hri node that serves /interaction/_simple_hri/'
                        'yesno_service, started by main.launch.py) or none (not offered)'),
        DeclareLaunchArgument(
            'extract', default_value='interaction',
            description='Who answers /interaction/extract: interaction, simple_hri or none, '
                        'as yesno'),
        DeclareLaunchArgument(
            'yesno_model', default_value='',
            description='With yesno:=interaction, the model of the binding\'s provider that '
                        'answers it (empty: the model of the questions, llm_model)'),
        DeclareLaunchArgument(
            'extract_model', default_value='',
            description='With extract:=interaction, the model that answers it, as '
                        'yesno_model'),
        OpaqueFunction(function=launch_setup),
    ])
