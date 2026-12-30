"""Generate shell completions for Bash, Zsh, or Fish."""

import argparse

import api_diff


def choices():
    """Use the launcher's usage lines, including continuation lines."""
    commands = {}
    for key, _ in api_diff.commands((api_diff.ROOT / "slop").read_bytes()):
        match key.split():
            case ["command", name]:
                commands[name] = {"--help"}
            case ["flag", name, option]:
                commands[name].add(option)
    for name in ("build", "check", "run", "focus"):
        commands[name].update(("--cache-dir", "--cache-stats"))
        if name != "focus":
            commands[name].add("--module-proofs")
    commands["cache"].update(("status", "prune", "clear"))
    commands["completions"].update(("bash", "zsh", "fish"))
    commands["pkg"].update(("digest", "lock", "check"))
    return {name: " ".join(sorted(items)) for name, items in commands.items()}


def main():
    parser = argparse.ArgumentParser(prog="slop completions", description=__doc__)
    parser.add_argument("shell", choices=("bash", "zsh", "fish"))
    shell = parser.parse_args().shell
    options = choices()
    commands = " ".join([*options, "--help"])
    subcommands = [(name, values) for name, values in options.items() if not name.startswith("-")]
    if shell == "fish":
        print(f"complete -c slop -f -n '__fish_use_subcommand' -a '{commands}'")
        for name, values in subcommands:
            print(f"complete -c slop -n '__fish_seen_subcommand_from {name}' -a '{values}'")
        return
    bash = shell == "bash"
    print("_slop() {")
    print("    local choices")
    print('    if (( COMP_CWORD == 1 )); then' if bash else '    if (( CURRENT == 2 )); then')
    print(f"        choices='{commands}'")
    print("    else")
    print('        case "${COMP_WORDS[1]}" in' if bash else '        case "$words[2]" in')
    for name, values in subcommands:
        print(f"            {name}) choices='{values}' ;;")
    print("        esac")
    print("    fi")
    if bash:
        print('    COMPREPLY=( $(compgen -W "$choices" -- "${COMP_WORDS[COMP_CWORD]}") )')
        print("}\ncomplete -o default -F _slop slop")
    else:
        print('    compadd -- ${=choices} || _files')
        print("}\ncompdef _slop slop")


if __name__ == "__main__":
    main()
