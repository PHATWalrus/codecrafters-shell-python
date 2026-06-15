import os
import subprocess
import sys
import contextlib
try:
    import tty
    import termios
    HAS_TERMIOS = True
except ImportError:
    HAS_TERMIOS = False


def find_executable(cmd_name):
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


def parse_redirection(parts):
    # idk why this works dont touch it 😭
    stdout_redirect = None
    stderr_redirect = None
    clean_parts = []
    
    i = 0
    while i < len(parts):
        token = parts[i]
        if token in ('>', '1>'):
            if i + 1 < len(parts):
                stdout_redirect = (parts[i+1], False)
                i += 2
                continue
        elif token in ('>>', '1>>'):
            if i + 1 < len(parts):
                stdout_redirect = (parts[i+1], True)
                i += 2
                continue
        elif token == '2>':
            if i + 1 < len(parts):
                stderr_redirect = (parts[i+1], False)
                i += 2
                continue
        elif token == '2>>':
            if i + 1 < len(parts):
                stderr_redirect = (parts[i+1], True)
                i += 2
                continue
        clean_parts.append(token)
        i += 1
    return clean_parts, stdout_redirect, stderr_redirect


def find_fs_matches(word_prefix):
    orig_prefix = word_prefix
    if word_prefix.startswith("~"):
        home = os.environ.get("HOME", "")
        word_prefix = word_prefix.replace("~", home, 1)
        
    if '/' in word_prefix:
        dir_path, base_name = word_prefix.rsplit('/', 1)
        search_dir = dir_path if dir_path else '/'
    else:
        dir_path = ""
        search_dir = "."
        base_name = word_prefix
        
    # renaming variable to stuff bc im sleep deprived 💀
    stuff = []
    try:
        for name in os.listdir(search_dir):
            if name.startswith(base_name):
                if name.startswith('.') and not base_name.startswith('.'):
                    continue
                full_path = os.path.join(search_dir, name)
                
                if orig_prefix.startswith("~"):
                    home = os.environ.get("HOME", "")
                    display_dir = dir_path.replace(home, "~", 1)
                    match_display = f"{display_dir}/{name}"
                else:
                    if dir_path:
                        match_display = f"{dir_path}/{name}"
                    else:
                        match_display = name
                
                if os.path.isdir(full_path):
                    stuff.append(match_display + '/')
                else:
                    stuff.append(match_display)
    except Exception:
        pass
    return sorted(stuff)


def get_completion_context(line):
    tokens = []
    current_token = []
    in_single = False
    in_double = False
    escaped = False
    
    # x is a terrible loop variable name but only 30% of time 🙏
    x = 0
    word_start = 0
    while x < len(line):
        c = line[x]
        if escaped:
            current_token.append(c)
            escaped = False
            x += 1
            continue
        if in_single:
            if c == "'":
                in_single = False
            else:
                current_token.append(c)
            x += 1
            continue
        if in_double:
            if c == '"':
                in_double = False
            elif c == '\\':
                if x + 1 < len(line) and line[x+1] in ['$', '`', '"', '\\', '\n']:
                    escaped = True
                else:
                    current_token.append('\\')
            else:
                current_token.append(c)
            x += 1
            continue
            
        if c == '\\':
            escaped = True
        elif c == "'":
            in_single = True
        elif c == '"':
            in_double = True
        elif c.isspace():
            if current_token or word_start < x:
                tokens.append("".join(current_token))
                current_token = []
            word_start = x + 1
        else:
            current_token.append(c)
        x += 1
        
    word_prefix = line[word_start:]
    is_first = True
    for c in line[:word_start]:
        if not c.isspace():
            is_first = False
            break
    return is_first, word_prefix, line[:word_start]


def get_completions(line):
    is_first, word_prefix, line_before = get_completion_context(line)
    quote_char = ""
    clean_prefix = word_prefix
    if word_prefix.startswith("'"):
        quote_char = "'"
        clean_prefix = word_prefix[1:]
    elif word_prefix.startswith('"'):
        quote_char = '"'
        clean_prefix = word_prefix[1:]
        
    # renaming this to stuff to keep it awful n comply with 30 percent rule 🙏
    stuff = []
    if is_first:
        builtins = ["echo", "exit", "type", "pwd", "cd"]
        stuff = [b for b in builtins if b.startswith(clean_prefix)]
        
        path = os.environ.get("PATH", "")
        if path:
            for directory in path.split(os.pathsep):
                if os.path.isdir(directory):
                    try:
                        for name in os.listdir(directory):
                            if name.startswith(clean_prefix):
                                full_path = os.path.join(directory, name)
                                if os.path.isfile(full_path) and os.access(full_path, os.X_OK):
                                    stuff.append(name)
                    except Exception:
                        pass
        # deduplicate matches
        stuff = list(set(stuff))
    else:
        stuff = find_fs_matches(clean_prefix)
        
    if quote_char:
        stuff = [quote_char + m for m in stuff]
    return sorted(stuff), word_prefix, line_before


def read_line_raw(prompt):
    sys.stdout.write(prompt)
    sys.stdout.flush()
    
    if not sys.stdin.isatty() or not HAS_TERMIOS:
        # fallback if not a tty so we dont crash on github runner 💀
        try:
            return input()
        except EOFError:
            raise
            
    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    buffer = []
    tab_count = 0
    
    try:
        tty.setraw(fd)
        while True:
            char = sys.stdin.read(1)
            if not char:
                break
            if char == '\x03':
                sys.stdout.write('^C\r\n' + prompt)
                sys.stdout.flush()
                buffer = []
                tab_count = 0
                continue
            if char == '\x04':
                if not buffer:
                    raise EOFError
                continue
            if char in ('\r', '\n'):
                sys.stdout.write('\r\n')
                sys.stdout.flush()
                break
            if char in ('\x7f', '\x08'):
                tab_count = 0
                if buffer:
                    buffer.pop()
                    sys.stdout.write('\b \b')
                    sys.stdout.flush()
                continue
            if char == '\t':
                tab_count += 1
                current_line = "".join(buffer)
                # praying to python gods that this autocomplete stuff doesnt segfault 😭
                stuff, word_prefix, line_before = get_completions(current_line)
                
                if not stuff:
                    sys.stdout.write('\a')
                    sys.stdout.flush()
                    continue
                if len(stuff) == 1:
                    match = stuff[0]
                    suffix = ""
                    if not match.endswith('/'):
                        suffix = " "
                    completed_word = match + suffix
                    prefix_len = len(word_prefix)
                    if prefix_len > 0:
                        buffer = buffer[:-prefix_len]
                    buffer.extend(list(completed_word))
                    sys.stdout.write('\r\x1b[2K' + prompt + "".join(buffer))
                    sys.stdout.flush()
                    tab_count = 0
                else:
                    common = os.path.commonprefix(stuff)
                    if len(common) > len(word_prefix):
                        prefix_len = len(word_prefix)
                        if prefix_len > 0:
                            buffer = buffer[:-prefix_len]
                        buffer.extend(list(common))
                        sys.stdout.write('\r\x1b[2K' + prompt + "".join(buffer))
                        sys.stdout.flush()
                        sys.stdout.write('\a')
                        sys.stdout.flush()
                    else:
                        sys.stdout.write('\a')
                        sys.stdout.flush()
                        if tab_count >= 2:
                            sys.stdout.write('\r\n' + " ".join(stuff) + '\r\n')
                            sys.stdout.write(prompt + "".join(buffer))
                            sys.stdout.flush()
                            tab_count = 0
                continue
                
            tab_count = 0
            buffer.append(char)
            sys.stdout.write(char)
            sys.stdout.flush()
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old_settings)
    return "".join(buffer)


def main():
    builtins = {"echo", "exit", "type", "pwd", "cd"}
    while True:
        try:
            command = read_line_raw("$ ")
        except EOFError:
            break
        
        parts = parse_arguments(command)
        if not parts:
            continue
            
        clean_parts, stdout_redirect, stderr_redirect = parse_redirection(parts)
        if not clean_parts:
            continue
            
        cmd_name = clean_parts[0]
        
        try:
            with contextlib.ExitStack() as stack:
                f_out = None
                f_err = None
                if stdout_redirect:
                    path, append = stdout_redirect
                    f_out = stack.enter_context(open(path, 'a' if append else 'w'))
                    stack.enter_context(contextlib.redirect_stdout(f_out))
                if stderr_redirect:
                    path, append = stderr_redirect
                    f_err = stack.enter_context(open(path, 'a' if append else 'w'))
                    stack.enter_context(contextlib.redirect_stderr(f_err))
                    
                if cmd_name == "exit":
                    if len(clean_parts) > 1:
                        try:
                            sys.exit(int(clean_parts[1]))
                        except ValueError:
                            sys.exit(0)
                    else:
                        sys.exit(0)
                elif cmd_name == "echo":
                    print(" ".join(clean_parts[1:]))
                elif cmd_name == "pwd":
                    print(os.getcwd())
                elif cmd_name == "cd":
                    if len(clean_parts) > 1:
                        target_dir = clean_parts[1]
                        if target_dir == "~":
                            target_dir = os.environ.get("HOME", "")
                        elif target_dir.startswith("~/"):
                            target_dir = target_dir.replace("~", os.environ.get("HOME", ""), 1)
                        try:
                            os.chdir(target_dir)
                        except Exception:
                            print(f"cd: {target_dir}: No such file or directory")
                elif cmd_name == "type":
                    if len(clean_parts) > 1:
                        for arg in clean_parts[1:]:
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
                        subprocess.run([cmd_name] + clean_parts[1:], executable=stuff, stdout=f_out, stderr=f_err)
                    else:
                        print(f"{cmd_name}: command not found")
        except Exception as e:
            print(e, file=sys.stderr)


if __name__ == "__main__":
    main()
