"""Store reusable export options separately from input and output paths."""
import argparse
import json
import math
import re
import sys
from pathlib import Path


def seconds(value):
    parts = value.split(':')
    if not 1 <= len(parts) <= 3:
        raise ValueError('Expected seconds or hh:mm:ss')
    result = 0
    for index, part in enumerate(parts):
        number = float(part)
        if not math.isfinite(number) or number < 0 or (index and number >= 60):
            raise ValueError('Invalid timestamp')
        result = result * 60 + number
    return result


def byte_limit(value):
    match = re.fullmatch(r'(\d+(?:\.\d+)?)(B|KB|MB|GB|KiB|MiB|GiB)?', value, re.I)
    if not match:
        raise ValueError('Expected a size like 25MB')
    unit = (match[2] or 'MB').upper()
    base = 1024 if 'I' in unit else 1000
    return int(float(match[1]) * base**'BKMG'.index(unit[0]))


def preset_path(directory, name):
    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}', name):
        raise ValueError('Use letters, numbers, dash or underscore for a preset name')
    return directory / (name + '.json')


def parse_with_presets(parser, formats, argv=None):
    argv = sys.argv[1:] if argv is None else argv
    options = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    options.add_argument('--settings-dir', type=Path, default=Path.home()/'.videomagic')
    options.add_argument('--use-preset', metavar='NAME')
    group = parser.add_argument_group('Named presets')
    group.add_argument('--settings-dir', type=Path, default=options.get_default('settings_dir'),
                       help='directory of JSON files (default ~/.videomagic)')
    group.add_argument('--use-preset', metavar='NAME', help='load saved settings')
    group.add_argument('--save-preset', metavar='NAME', help='save settings under a new name')
    config, _ = options.parse_known_args(argv)
    keys = ['crop', 'focus', 'preset', 'fps', 'parallel', 'max_size', 'quality', 'encoder',
            'interpolate', 'max', 'ultra', 'metrics', 'all_formats', *formats]
    if config.use_preset:
        path = preset_path(config.settings_dir, config.use_preset)
        values = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(values, dict) or values.keys() - set(keys):
            raise ValueError('Unknown preset setting')
        # Let argparse validate the saved values just like command-line arguments.
        defaults = []
        for key, value in values.items():
            flag = '--' + key.replace('_', '-')
            if isinstance(value, bool):
                if value:
                    defaults.append(flag)
            else:
                defaults.append(f'{flag}={value}')
        args = parser.parse_args(defaults + argv)
    else:
        args = parser.parse_args(argv)
    args.preset_keys = keys
    return args


def save_preset(args):
    path = preset_path(args.settings_dir, args.save_preset)
    values = {key: getattr(args, key) for key in args.preset_keys
              if getattr(args, key) is not None and getattr(args, key) is not False}
    if args.focus != 'auto':
        values['focus'] = f'{args.focus * 100:g}%'
    if args.max_size:
        values['max_size'] = f'{args.max_size}B'
    if args.all:
        if args.bash_compat:
            values.update(youtube=True, tiktok=True, instagram=True)
        else:
            values['all_formats'] = True
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open('x', encoding='utf-8') as handle:
        json.dump(values, handle, indent=2)
        handle.write('\n')
    print(f'Saved preset {path}')
