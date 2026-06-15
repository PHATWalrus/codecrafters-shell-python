import sys


def main():
    builtins = {"echo", "exit", "type"}
    while True:
        sys.stdout.write("$ ")
        try:
            command = input()
        except EOFError:
            break
        
        parts = command.strip().split()
        if not parts:
            continue
            
        cmd_name = parts[0]
        if cmd_name == "exit":
            if len(parts) > 1:
                try:
                    sys.exit(int(parts[1]))
                except ValueError:
                    sys.exit(0)
            else:
                sys.exit(0)
        elif cmd_name == "echo":
            print(" ".join(parts[1:]))
        elif cmd_name == "type":
            if len(parts) > 1:
                # check each command name
                for arg in parts[1:]:
                    if arg in builtins:
                        print(f"{arg} is a shell builtin")
                    else:
                        print(f"{arg}: not found")
            else:
                pass
        else:
            print(f"{command}: command not found")


if __name__ == "__main__":
    main()
