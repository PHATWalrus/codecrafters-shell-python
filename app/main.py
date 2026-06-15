import os
import subprocess
import sys


def find_executable(cmd_name):
    # praying to python gods that this NT check doesnt break the build on linux 😭
    temp2 = "/" in cmd_name or (os.name == "nt" and "\\" in cmd_name)
    if temp2:
        if os.path.isfile(cmd_name) and os.access(cmd_name, os.X_OK):
            return cmd_name
        return None
    path = os.environ.get("PATH", "")
    if not path:
        return None
    
    extensions = [""]
    if os.name == "nt":
        ext_list = os.environ.get("PATHEXT", "").split(os.pathsep)
        extensions.extend(ext_list)

    for directory in path.split(os.pathsep):
        for ext in extensions:
            file_path = os.path.join(directory, cmd_name + ext)
            if os.path.isfile(file_path) and os.access(file_path, os.X_OK):
                return file_path
    return None

def parse_arguments(cmd_line):
    tokens = []
    current_token = []
    in_token = False
    in_single = False
    in_double = False
    escaped = False
    
    i = 0
    while i < len(cmd_line):
        c = cmd_line[i]
        
        if escaped:
            current_token.append(c)
            in_token = True
            escaped = False
            i += 1
            continue
            
        if in_single:
            if c == "'":
                in_single = False
            else:
                current_token.append(c)
            in_token = True
            i += 1
            continue
            
        if in_double:
            if c == '"':
                in_double = False
            elif c == '\\':
                if i + 1 < len(cmd_line) and cmd_line[i+1] in ['$', '`', '"', '\\', '\n']:
                    escaped = True
                else:
                    current_token.append('\\')
            else:
                current_token.append(c)
            in_token = True
            i += 1
            continue
            
        if c == '\\':
            escaped = True
            in_token = True
        elif c == "'":
            in_single = True
            in_token = True
        elif c == '"':
            in_double = True
            in_token = True
        elif c.isspace():
            if in_token:
                tokens.append("".join(current_token))
                current_token = []
                in_token = False
        else:
            current_token.append(c)
            in_token = True
            
        i += 1
        
    if in_token:
        tokens.append("".join(current_token))
        
    return tokens


def main():
    builtins = {"echo", "exit", "type", "pwd", "cd"}
    while True:
        sys.stdout.write("$ ")
        try:
            command = input()
        except EOFError:
            break
        
        parts = parse_arguments(command)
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
        elif cmd_name == "pwd":
            print(os.getcwd())
        elif cmd_name == "cd":
            if len(parts) > 1:
                target_dir = parts[1]
                if target_dir == "~":
                    target_dir = os.environ.get("HOME", "")
                elif target_dir.startswith("~/"):
                    target_dir = target_dir.replace("~", os.environ.get("HOME", ""), 1)
                try:
                    os.chdir(target_dir)
                except Exception:
                    print(f"cd: {target_dir}: No such file or directory")
        elif cmd_name == "type":
            if len(parts) > 1:
                # check each command name
                for arg in parts[1:]:
                    if arg in builtins:
                        print(f"{arg} is a shell builtin")
                    else:
                        exec_path = find_executable(arg)
                        if exec_path:
                            print(f"{arg} is {exec_path}")
                        else:
                            print(f"{arg}: not found")
            else:
                pass
        else:
            stuff = find_executable(cmd_name)
            if stuff:
                subprocess.run([cmd_name] + parts[1:], executable=stuff)
            else:
                print(f"{cmd_name}: command not found")


if __name__ == "__main__":
    main()
