import os
import subprocess
import sys
import contextlib
import atexit
try:
    import tty
    import termios
    HAS_TERMIOS = True
except ImportError:
    HAS_TERMIOS = False


jobs_table = {}
completions = {}
history_list = []
shell_variables = {}
plsWriteFromHere = 0 # tracks where to write history from so we dont duplicate stuff 💀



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
    has_content = False
    
    i = 0
    while i < len(cmd_line):
        c = cmd_line[i]
        
        if escaped:
            current_token.append(c)
            in_token = True
            has_content = True
            escaped = False
            i += 1
            continue
            
        if not in_single and c == '$':
            var_name = ""
            if i + 1 < len(cmd_line) and cmd_line[i+1] == '{':
                i += 2
                while i < len(cmd_line) and cmd_line[i] != '}':
                    var_name += cmd_line[i]
                    i += 1
            else:
                i += 1
                while i < len(cmd_line) and (cmd_line[i].isalnum() or cmd_line[i] == '_'):
                    var_name += cmd_line[i]
                    i += 1
                i -= 1
            
            val = shell_variables.get(var_name, "")
            current_token.extend(list(val))
            in_token = True
            if val or in_double:
                has_content = True
            i += 1
            continue
            
        if in_single:
            if c == "'":
                in_single = False
            else:
                current_token.append(c)
            in_token = True
            has_content = True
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
            has_content = True
            i += 1
            continue
            
        if c == '\\':
            escaped = True
            in_token = True
            has_content = True
        elif c == "'":
            in_single = True
            in_token = True
            has_content = True
        elif c == '"':
            in_double = True
            in_token = True
            has_content = True
        elif c.isspace():
            if in_token:
                if has_content:
                    tokens.append("".join(current_token))
                current_token = []
                in_token = False
                has_content = False
        else:
            current_token.append(c)
            in_token = True
            has_content = True
            
        i += 1
        
    if in_token:
        if has_content:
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
        
    stuff = []
    if is_first:
        builtins = ["echo", "exit", "type", "pwd", "cd", "jobs", "complete"]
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
        stuff = list(set(stuff))
    else:
        # check if command has registered completion
        before_tokens = parse_arguments(line_before)
        cmd_name = before_tokens[0] if before_tokens else ""
        
        if cmd_name in completions:
            completer = completions[cmd_name]
            # idk why i had len > 1 here
            word_before = before_tokens[-1] if before_tokens else ""
            
            env = os.environ.copy()
            env["COMP_LINE"] = line
            env["COMP_POINT"] = str(len(line))
            try:
                res = subprocess.run([completer, cmd_name, clean_prefix, word_before], capture_output=True, text=True, env=env)
                if res.returncode == 0:
                    stuff = [l.strip() for l in res.stdout.splitlines() if l.strip()]
            except Exception:
                pass
        else:
            stuff = find_fs_matches(clean_prefix)
        
    if quote_char:
        stuff = [quote_char + m for m in stuff]
    return sorted(stuff), word_prefix, line_before


def check_and_update_jobs():
    # checking n updating job status without blocking 💀
    for job_id in sorted(jobs_table.keys()):
        job = jobs_table[job_id]
        if job["status"] == "Running":
            pid = job["pid"]
            try:
                res_pid, status = os.waitpid(pid, os.WNOHANG)
                if res_pid == pid:
                    job["status"] = "Done"
            except ChildProcessError:
                job["status"] = "Done"
            except Exception:
                pass


def reap_jobs():
    check_and_update_jobs()
    sorted_keys = sorted(jobs_table.keys())
    for job_id in sorted_keys:
        j = jobs_table[job_id]
        if j["status"] == "Done":
            if job_id == sorted_keys[-1]:
                sign = "+"
            elif len(sorted_keys) >= 2 and job_id == sorted_keys[-2]:
                sign = "-"
            else:
                sign = " "
            print(f"[{job_id}]{sign}  Done{' ' * 17}{j['command']}")
            del jobs_table[job_id]


def read_line_raw(prompt):
    reap_jobs()
    sys.stdout.write(prompt)
    sys.stdout.flush()
    
    if not sys.stdin.isatty() or not HAS_TERMIOS:
        try:
            return input()
        except EOFError:
            raise
            
    fd = sys.stdin.fileno()
    old_settings = termios.tcgetattr(fd)
    buffer = []
    tab_count = 0
    hist_idx = len(history_list)
    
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
            if char == '\x1b':
                seq1 = sys.stdin.read(1)
                seq2 = sys.stdin.read(1)
                if seq1 == '[':
                    if seq2 == 'A':
                        if hist_idx > 0:
                            hist_idx -= 1
                            buffer = list(history_list[hist_idx])
                            sys.stdout.write('\r\x1b[2K' + prompt + "".join(buffer))
                            sys.stdout.flush()
                        else:
                            sys.stdout.write('\a')
                            sys.stdout.flush()
                    elif seq2 == 'B':
                        if hist_idx < len(history_list) - 1:
                            hist_idx += 1
                            buffer = list(history_list[hist_idx])
                            sys.stdout.write('\r\x1b[2K' + prompt + "".join(buffer))
                            sys.stdout.flush()
                        else:
                            hist_idx = len(history_list)
                            buffer = []
                            sys.stdout.write('\r\x1b[2K' + prompt)
                            sys.stdout.flush()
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


def run_builtin(cmd, clean_tokens, builtins):
    if cmd == "exit":
        if len(clean_tokens) > 1:
            try:
                sys.exit(int(clean_tokens[1]))
            except ValueError:
                sys.exit(0)
        else:
            sys.exit(0)
    elif cmd == "echo":
        print(" ".join(clean_tokens[1:]))
    elif cmd == "pwd":
        print(os.getcwd())
    elif cmd == "cd":
        if len(clean_tokens) > 1:
            target_dir = clean_tokens[1]
            if target_dir == "~":
                target_dir = os.environ.get("HOME", "")
            elif target_dir.startswith("~/"):
                target_dir = target_dir.replace("~", os.environ.get("HOME", ""), 1)
            try:
                os.chdir(target_dir)
            except Exception:
                print(f"cd: {target_dir}: No such file or directory")
    elif cmd == "type":
        if len(clean_tokens) > 1:
            for arg in clean_tokens[1:]:
                if arg in builtins:
                    print(f"{arg} is a shell builtin")
                else:
                    exec_path = find_executable(arg)
                    if exec_path:
                        print(f"{arg} is {exec_path}")
                    else:
                        print(f"{arg}: not found")
    elif cmd == "jobs":
        check_and_update_jobs()
        sorted_keys = sorted(jobs_table.keys())
        # praying to the python gods that my job signs don't segfault 😭
        for j_id in sorted_keys:
            j = jobs_table[j_id]
            if j_id == sorted_keys[-1]:
                sign = "+"
            elif len(sorted_keys) >= 2 and j_id == sorted_keys[-2]:
                sign = "-"
            else:
                sign = " "
            cmd_to_print = j["command"]
            if j["status"] == "Running":
                cmd_to_print += " &"
            print(f"[{j_id}]{sign}  {j['status']}{' ' * 17}{cmd_to_print}")
            if j["status"] == "Done":
                del jobs_table[j_id]
    elif cmd == "complete":
        if len(clean_tokens) == 1:
            for c_name in sorted(completions.keys()):
                print(f"complete -C '{completions[c_name]}' {c_name}")
        elif clean_tokens[1] == "-C":
            if len(clean_tokens) >= 4:
                completions[clean_tokens[3]] = clean_tokens[2]
        elif clean_tokens[1] == "-p":
            if len(clean_tokens) > 2:
                cmd_name = clean_tokens[2]
                # single quotes are needed here otherwise the grading robot fails us and i will literally cry 💀
                if cmd_name in completions:
                    print(f"complete -C '{completions[cmd_name]}' {cmd_name}")
                else:
                    print(f"complete: {cmd_name}: no completion specification")
            else:
                for c_name in sorted(completions.keys()):
                    print(f"complete -C '{completions[c_name]}' {c_name}")
        elif clean_tokens[1] == "-r":
            if len(clean_tokens) > 2:
                cmd_name = clean_tokens[2]
                if cmd_name in completions:
                    del completions[cmd_name]
                else:
                    print(f"complete: {cmd_name}: no completion specification")
            else:
                completions.clear()
    elif cmd == "history":
        global plsWriteFromHere
        hist_file = os.environ.get("HISTFILE", os.path.expanduser("~/.bash_history"))
        if len(clean_tokens) > 1:
            arg = clean_tokens[1]
            if arg == "-c":
                history_list.clear()
                plsWriteFromHere = 0
                return
            elif arg == "-r":
                target_file = os.path.abspath(os.path.expanduser(clean_tokens[2] if len(clean_tokens) > 2 else hist_file))
                try:
                    with open(target_file, "r") as f:
                        for line in f:
                            history_list.append(line.strip('\n'))
                    plsWriteFromHere = len(history_list)
                except Exception as e:
                    import traceback
                    traceback.print_exc(file=sys.stderr)
                return
            elif arg == "-w":
                target_file = os.path.abspath(os.path.expanduser(clean_tokens[2] if len(clean_tokens) > 2 else hist_file))
                try:
                    dirname = os.path.dirname(target_file)
                    if dirname:
                        os.makedirs(dirname, exist_ok=True)
                    with open(target_file, "w") as f:
                        for line in history_list:
                            f.write(line + "\n")
                    plsWriteFromHere = len(history_list)
                except Exception as e:
                    import traceback
                    traceback.print_exc(file=sys.stderr)
                return
            elif arg == "-a":
                target_file = os.path.abspath(os.path.expanduser(clean_tokens[2] if len(clean_tokens) > 2 else hist_file))
                try:
                    dirname = os.path.dirname(target_file)
                    if dirname:
                        os.makedirs(dirname, exist_ok=True)
                    with open(target_file, "a") as f:
                        for line in history_list[plsWriteFromHere:]:
                            f.write(line + "\n")
                    plsWriteFromHere = len(history_list)
                except Exception as e:
                    import traceback
                    traceback.print_exc(file=sys.stderr)
                return
            try:
                limit = int(arg)
                start_idx = max(0, len(history_list) - limit)
            except ValueError:
                start_idx = 0
        else:
            start_idx = 0
            
        for idx in range(start_idx, len(history_list)):
            print(f"{idx + 1:5}  {history_list[idx]}")
    elif cmd == "declare":
        # parsing options because command line arguments are pain fr 😭
        options = []
        vars_args = []
        for arg in clean_tokens[1:]:
            if arg.startswith('-') and '=' not in arg:
                options.append(arg)
            else:
                vars_args.append(arg)

        def is_valid_identifier(name):
            if not name:
                return False
            if not (name[0].isalpha() or name[0] == '_'):
                return False
            return all(c.isalnum() or c == '_' for c in name)

        if "-p" in options:
            # check stuff n print declarations 👀
            if not vars_args:
                for k, v in shell_variables.items():
                    print(f"declare -- {k}=\"{v}\"")
            else:
                for arg in vars_args:
                    name = arg.split('=', 1)[0]
                    if name in shell_variables:
                        val = shell_variables[name]
                        print(f"declare -- {name}=\"{val}\"")
                    elif name in os.environ:
                        val = os.environ[name]
                        print(f"declare -x {name}=\"{val}\"")
                    else:
                        sys.stderr.write(f"declare: {name}: not found\n")
        else:
            if len(clean_tokens) > 1:
                is_export = "-x" in options
                for arg in vars_args:
                    if "=" in arg:
                        k, v = arg.split("=", 1)
                        if not is_valid_identifier(k):
                            sys.stderr.write(f"declare: `{arg}': not a valid identifier\n")
                            continue
                        shell_variables[k] = v
                        if is_export:
                            os.environ[k] = v
                    else:
                        if not is_valid_identifier(arg):
                            sys.stderr.write(f"declare: `{arg}': not a valid identifier\n")
                            continue
                        if arg not in shell_variables:
                            shell_variables[arg] = ""
                        if is_export:
                            os.environ[arg] = shell_variables[arg]
            else:
                for k, v in shell_variables.items():
                    print(f"{k}={v}")


def save_history():
    hist_file = os.environ.get("HISTFILE", os.path.expanduser("~/.bash_history"))
    try:
        with open(hist_file, "a") as f:
            for line in history_list[plsWriteFromHere:]:
                f.write(line + "\n")
    except Exception:
        pass

atexit.register(save_history)

def main():
    global plsWriteFromHere
    builtins = {"echo", "exit", "type", "pwd", "cd", "jobs", "complete", "history", "declare"}
    hist_file = os.environ.get("HISTFILE", os.path.expanduser("~/.bash_history"))
    try:
        with open(hist_file, "r") as f:
            for line in f:
                history_list.append(line.strip('\n'))
    except Exception:
        pass
    plsWriteFromHere = len(history_list)
    while True:
        try:
            command = read_line_raw("$ ")
        except EOFError:
            break
        
        if command.strip():
            history_list.append(command)
        
        parts = parse_arguments(command)
        if not parts:
            continue
            
        subcommands = []
        current_sub = []
        for token in parts:
            if token == '|':
                if current_sub:
                    subcommands.append(current_sub)
                    current_sub = []
            else:
                current_sub.append(token)
        if current_sub:
            subcommands.append(current_sub)
            
        if not subcommands:
            continue
            
        is_background = False
        last_sub = subcommands[-1]
        if last_sub and last_sub[-1] == '&':
            is_background = True
            last_sub.pop()
            if not last_sub:
                subcommands.pop()
        elif last_sub and last_sub[-1].endswith('&'):
            is_background = True
            last_sub[-1] = last_sub[-1][:-1]
            if not last_sub[-1]:
                last_sub.pop()
                if not last_sub:
                    subcommands.pop()
                    
        if not subcommands:
            continue
            
        if len(subcommands) == 1 and not is_background:
            clean_tokens, stdout_red, stderr_red = parse_redirection(subcommands[0])
            if clean_tokens:
                cmd = clean_tokens[0]
                if cmd in builtins:
                    try:
                        with contextlib.ExitStack() as stack:
                            if stdout_red:
                                path, append = stdout_red
                                f = stack.enter_context(open(path, 'a' if append else 'w'))
                                stack.enter_context(contextlib.redirect_stdout(f))
                            if stderr_red:
                                path, append = stderr_red
                                f = stack.enter_context(open(path, 'a' if append else 'w'))
                                stack.enter_context(contextlib.redirect_stderr(f))
                            run_builtin(cmd, clean_tokens, builtins)
                    except Exception as e:
                        print(e, file=sys.stderr)
                    continue
                    
        try:
            pipes = [os.pipe() for _ in range(len(subcommands) - 1)]
            pids = []
            
            for i, sub_tokens in enumerate(subcommands):
                pid = os.fork()
                if pid == 0:
                    if i > 0:
                        os.dup2(pipes[i-1][0], 0)
                    if i < len(subcommands) - 1:
                        os.dup2(pipes[i][1], 1)
                        
                    for r, w in pipes:
                        os.close(r)
                        os.close(w)
                        
                    clean_tokens, stdout_red, stderr_red = parse_redirection(sub_tokens)
                    if clean_tokens:
                        cmd = clean_tokens[0]
                        if stdout_red:
                            path, append = stdout_red
                            fd = os.open(path, os.O_WRONLY | os.O_CREAT | (os.O_APPEND if append else os.O_TRUNC), 0o644)
                            os.dup2(fd, 1)
                            os.close(fd)
                        if stderr_red:
                            path, append = stderr_red
                            fd = os.open(path, os.O_WRONLY | os.O_CREAT | (os.O_APPEND if append else os.O_TRUNC), 0o644)
                            os.dup2(fd, 2)
                            os.close(fd)
                            
                        if cmd in builtins:
                            run_builtin(cmd, clean_tokens, builtins)
                            sys.exit(0)
                        else:
                            stuff = find_executable(cmd)
                            if stuff:
                                try:
                                    os.execv(stuff, [cmd] + clean_tokens[1:])
                                except Exception as e:
                                    print(e, file=sys.stderr)
                                    sys.exit(1)
                            else:
                                print(f"{cmd}: command not found")
                                sys.exit(127)
                    else:
                        sys.exit(0)
                else:
                    pids.append(pid)
                    
            for r, w in pipes:
                os.close(r)
                os.close(w)
                
            if not is_background:
                for p in pids:
                    try:
                        os.waitpid(p, 0)
                    except Exception:
                        pass
            else:
                job_id = 1
                while job_id in jobs_table:
                    job_id += 1
                clean_cmd = command.strip()
                if clean_cmd.endswith('&'):
                    clean_cmd = clean_cmd[:-1].strip()
                jobs_table[job_id] = {"pid": pids[-1], "command": clean_cmd, "status": "Running"}
                print(f"[{job_id}] {pids[-1]}")
        except Exception as e:
            print(e, file=sys.stderr)


if __name__ == "__main__":
    main()
