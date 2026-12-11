# Copyright 2026 Álvaro Quintana Camacho
# Copyright 2026 Rodrigo Pérez-Rodríguez
#
# Licensed under the MIT License. See the LICENSE file of the repository.

"""The whole stack: the speech capability and the interaction system (with its interpretation
server, which asks the model), with the shared app_params.yaml. This is what the GUI starts.

  ros2 launch interaction_system main.launch.py                     # simple_hri, English
  ros2 launch interaction_system main.launch.py language:=es        # Spanish
  ros2 launch interaction_system main.launch.py speech:=none        # simulation (interaction_sim)

The speech capability is simple_hri: actions that listen and speak when the behaviors ask
(faster-whisper with Silero VAD and Piper by default, or Whisper and MMS-TTS).

The rest of the robot uses the basic skills of the interaction system (/interaction/say, listen,
yesno, extract), never simple_hri directly; yesno and extract name the engine of each:

  ros2 launch interaction_system main.launch.py yesno:=keywords extract:=ollama
"""

import os

import yaml

from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node

# The languages are the language files of the interaction intelligence (config/languages/*.yaml):
# each gives the name the intelligence uses and the speech settings of simple_hri in that
# language (recognition language, Piper voice and speaker, MMS-TTS voice)
from interaction_intelligence.languages import (
    LanguageFileError, UnknownLanguageError, load_language)


def configured_language(params_files) -> str:
    """The intelligence's `language` in the last parameter file setting it (English when none
    does)."""
    language = 'English'
    for path in params_files:
        with open(path, encoding='utf-8') as f:
            data = yaml.safe_load(f) or {}
        name = ((data.get('interaction_intelligence') or {}).get('ros__parameters') or {}).get(
            'language')
        if name:
            language = name
    return language


# The noise of the room as simple_hri's levels (its launch file, background_noise): a sound is
# voice only if it is this many dB above the background measured while waiting for the person
BACKGROUND_NOISE = {'low': 4.0, 'medium': 6.0, 'high': 8.0}


def noise_margin(value):
    """background_noise (low, medium, high, or a number of dB) as simple_hri's noise_margin."""
    if value in BACKGROUND_NOISE:
        return BACKGROUND_NOISE[value]
    try:
        return float(value)
    except ValueError:
        raise RuntimeError(f'background_noise: low, medium, high or a number of dB, not {value!r}')


# The engines of the basic skills yes/no and extract (/interaction/yesno, /interaction/extract):
# interaction (the system's own model), none, or one of simple_hri's, started here and reached
# by the node basic_skills under a hidden name (the clients use only the interaction system's)
SIMPLE_HRI_ENGINES = {
    'yesno': ('keywords', 'local', 'ollama', 'hf', 'openai'),
    'extract': ('local', 'ollama', 'hf', 'openai'),
}
# The default model of each simple_hri engine (its launch file's defaults)
SIMPLE_HRI_MODELS = {'local': 'Qwen/Qwen2.5-1.5B-Instruct', 'ollama': 'qwen2.5:7b',
                     'hf': 'meta-llama/Meta-Llama-3-8B-Instruct', 'openai': 'gpt-4.1-mini'}
SIMPLE_HRI_SERVICES = {'yesno': '/interaction/_simple_hri/yesno_service',
                       'extract': '/interaction/_simple_hri/extract_service'}


def basic_skill_nodes(context, stt_language: str) -> tuple[list, dict]:
    """The simple_hri nodes of the basic skills yes/no and extract whose engine is one of
    simple_hri's, and the engine of each for the node basic_skills (interaction, simple_hri or
    none)."""
    chosen, nodes, local = {}, [], {}
    for skill, engines in SIMPLE_HRI_ENGINES.items():
        engine = LaunchConfiguration(skill).perform(context)
        if engine in ('interaction', 'none'):
            chosen[skill] = engine
            continue
        if engine not in engines:
            raise RuntimeError(f"{skill}: interaction, none or one of simple_hri's engines "
                               f"({', '.join(engines)}), not '{engine}'")
        if stt_language not in ('es', 'en'):
            raise RuntimeError(f"{skill}:={engine}: simple_hri has prompts and word lists only "
                               f"for es and en, not '{stt_language}' (use {skill}:=interaction)")
        chosen[skill] = 'simple_hri'
        model = (LaunchConfiguration(f'{skill}_model').perform(context).strip()
                 or SIMPLE_HRI_MODELS.get(engine, ''))
        prompts = {'prompt_file': f'prompts_{stt_language}.yaml'}
        if engine == 'local':
            local[skill] = model
            continue
        if engine == 'keywords':
            params = {'language': stt_language}
        elif engine == 'ollama':
            params = {**prompts, 'model': model,
                      'host': LaunchConfiguration('ollama_host').perform(context)}
        elif engine == 'hf':
            params = {**prompts, 'model_id': model}
        else:  # openai
            params = {**prompts, 'model': model}
        nodes.append(Node(
            package='simple_hri', executable=f'{skill}_{engine}', name=f'{skill}_service_node',
            output='screen', parameters=[params],
            remappings=[(f'{skill}_service', SIMPLE_HRI_SERVICES[skill])]))
    if local:
        # One llm_local node serves both, so that the model is loaded once (the model of yesno
        # when they differ)
        nodes.append(Node(
            package='simple_hri', executable='llm_local', name='llm_local_node', output='screen',
            parameters=[{'prompt_file': f'prompts_{stt_language}.yaml',
                         'model_id': local.get('yesno') or local['extract'], 'use_gpu': True,
                         'yesno': 'yesno' in local, 'extract': 'extract' in local}],
            remappings=[(f'{skill}_service', SIMPLE_HRI_SERVICES[skill])
                        for skill in SIMPLE_HRI_SERVICES]))
    return nodes, chosen


def launch_setup(context):
    pkg_dir = get_package_share_directory('interaction_system')
    app_params = LaunchConfiguration('params_file').perform(context) or os.path.join(
        pkg_dir, 'config', 'app_params.yaml')
    if not os.path.isfile(app_params):
        raise FileNotFoundError(f'Config not found: {app_params}')

    # When launched from the GUI, DIALOSTACK_GUI_PARAMS points to a temporary YAML file
    # generated from the Config Editor. It is applied after app_params so its values take
    # precedence (ROS 2 applies params files in order).
    gui_override = os.environ.get('DIALOSTACK_GUI_PARAMS', '')
    extra = [gui_override] if gui_override and os.path.isfile(gui_override) else []

    speech = LaunchConfiguration('speech').perform(context)
    # The language: the launch argument, or else the one of the parameter files (the GUI's last)
    language = LaunchConfiguration('language').perform(context)
    if not language:
        language = configured_language([app_params] + extra)
    try:
        lang = load_language(language)
    except (UnknownLanguageError, LanguageFileError) as exc:
        raise RuntimeError(str(exc)) from None
    language_name, speech_settings = lang.name, lang.speech
    stt_language = speech_settings['stt_language']

    if speech == 'simple_hri':
        stt = LaunchConfiguration('stt').perform(context)
        tts = LaunchConfiguration('tts').perform(context)
        if stt not in ('faster_whisper', 'whisper') or tts not in ('piper', 'mms'):
            raise RuntimeError('stt: faster_whisper or whisper; tts: piper or mms')
        if tts == 'piper':
            tts_params = {'lang_code': stt_language, 'voice': speech_settings['piper_voice'],
                          'play_sound': True}
            if speech_settings['piper_speaker'] >= 0:
                tts_params['speaker'] = speech_settings['piper_speaker']
        else:
            tts_params = {'lang_code': speech_settings['mms_voice'], 'use_gpu': True,
                          'play_sound': True}
        stt_params = {
            'model': LaunchConfiguration('whisper_model').perform(context),
            'language': stt_language,
        }
        input_device = LaunchConfiguration('input_device').perform(context)
        if input_device:
            stt_params['input_device'] = input_device
        stt_params['device'] = LaunchConfiguration('stt_device').perform(context)
        stt_params['noise_margin'] = noise_margin(
            LaunchConfiguration('background_noise').perform(context))
        speech_nodes = [
            Node(
                package='simple_hri',
                executable=f'stt_{stt}',
                name='stt_service_node',
                output='screen',
                parameters=[stt_params],
            ),
            Node(
                package='simple_hri',
                executable=f'tts_{tts}',
                name='tts_service_node',
                output='screen',
                parameters=[tts_params],
            ),
        ]
    elif speech == 'none':
        # No speech nodes: another node provides the capability (e.g. the simulated user of
        # interaction_sim, which serves simple_hri's actions)
        speech_nodes = []
    else:
        raise RuntimeError(
            f"Unknown speech capability '{speech}': simple_hri or none")

    # The basic skills yes/no and extract: the simple_hri nodes of those answered by simple_hri
    basic_nodes, basic_engines = basic_skill_nodes(context, stt_language)

    # The model binding (llm_manager_node's parameters of app_params.yaml) configures the
    # interpretation server that interaction_system.launch.py starts; the former gateway
    # (ros2_llm_manager) is not started
    return speech_nodes + basic_nodes + [
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(
                os.path.join(pkg_dir, 'launch', 'interaction_system.launch.py')),
            launch_arguments={
                'params_file': app_params,
                'config_file': LaunchConfiguration('config_file').perform(context) or os.path.join(
                    pkg_dir, 'config', 'interaction_behaviors_config.yaml'),
                'catalog_file': LaunchConfiguration('catalog_file').perform(context) or os.path.join(
                    pkg_dir, 'config', 'interaction_orchestrator_params.yaml'),
                'language': language_name,
                'ollama_host': LaunchConfiguration('ollama_host').perform(context),
                'yesno': basic_engines['yesno'],
                'extract': basic_engines['extract'],
                'yesno_model': LaunchConfiguration('yesno_model').perform(context),
                'extract_model': LaunchConfiguration('extract_model').perform(context),
            }.items(),
        ),
    ]


def generate_launch_description():
    return LaunchDescription([
        DeclareLaunchArgument(
            'speech', default_value='simple_hri',
            description='The speech capability: simple_hri, or none (provided by '
                        'another node, e.g. the simulation)'),
        DeclareLaunchArgument(
            'language', default_value='',
            description='Language of the conversation: a language file of the interaction '
                        'intelligence, by name or code (en, es, English, Spanish...; empty: the '
                        'language of the parameter files, English by default)'),
        DeclareLaunchArgument(
            'params_file', default_value='',
            description='Parameters of the nodes (empty: config/app_params.yaml)'),
        DeclareLaunchArgument(
            'config_file', default_value='',
            description='koch2 configuration: the orchestrator and the runners '
                        '(empty: config/interaction_behaviors_config.yaml)'),
        DeclareLaunchArgument(
            'catalog_file', default_value='',
            description='The catalog of dialogue behaviors '
                        '(empty: config/interaction_orchestrator_params.yaml)'),
        DeclareLaunchArgument(
            'stt', default_value='faster_whisper',
            description="simple_hri's speech-to-text: faster_whisper (faster-whisper + Silero VAD) "
                        'or whisper (Whisper + webrtcvad)'),
        DeclareLaunchArgument(
            'tts', default_value='piper',
            description="simple_hri's text-to-speech: piper (Piper voices) or mms (MMS-TTS)"),
        DeclareLaunchArgument(
            'whisper_model', default_value='small',
            description='Whisper model of simple_hri: tiny, base, small, medium, large(-v3)'),
        DeclareLaunchArgument(
            'stt_device', default_value='cpu',
            description="Where simple_hri's speech recognition runs: cpu (leaves the GPU to a "
                        'local language model), cuda, or auto (the GPU if there is one)'),
        DeclareLaunchArgument(
            'input_device', default_value='',
            description="The microphone of simple_hri's faster_whisper (a sounddevice name or "
                        "index; empty: PortAudio's default). 'default' goes through the system's "
                        'sound server, which converts the sample rate'),
        DeclareLaunchArgument(
            'background_noise', default_value='medium',
            description="The noise of the room for simple_hri's speech recognition: low, medium "
                        'or high (a sound is voice only 4, 6 or 8 dB above the background '
                        'measured while waiting), or a number of dB'),
        DeclareLaunchArgument(
            'ollama_host', default_value='',
            description='The Ollama of the model binding, as host[:port]: empty keeps the '
                        'parameter files (127.0.0.1:11434, Ollama on this computer); '
                        'localhost:11439 is a GPU server through its SSH tunnel '
                        '(docs/GPU_SERVER.md)'),
        DeclareLaunchArgument(
            'yesno', default_value='interaction',
            description='Who answers /interaction/yesno: interaction (the system\'s own model, '
                        'the binding of the parameter files), none (not offered), or an '
                        'engine of simple_hri started here: keywords (word lists, no model), '
                        'local, ollama, hf or openai'),
        DeclareLaunchArgument(
            'extract', default_value='interaction',
            description='Who answers /interaction/extract: interaction, none, or an engine '
                        'of simple_hri: local, ollama, hf or openai'),
        DeclareLaunchArgument(
            'yesno_model', default_value='',
            description='The model of yesno: with interaction, a model of the binding\'s '
                        'provider (empty: the model of the questions); with a simple_hri '
                        'engine, its model (empty: the engine\'s default, e.g. qwen2.5:7b for '
                        'ollama)'),
        DeclareLaunchArgument(
            'extract_model', default_value='',
            description='The model of extract, as yesno_model'),
        OpaqueFunction(function=launch_setup),
    ])
