"""Explains a command word by word while it is being typed."""

import re
import subprocess
from functools import lru_cache

# name: (what it does, an example, what its flags mean, what each word after it means)
COMMANDS = {
    "pwd": ("print where you are", "pwd", {}, []),
    "ls": ("list what is in a folder", "ls -l", {"l": "with details", "a": "hidden files too", "h": "sizes easy to read", "t": "newest first", "r": "backwards"}, ["the folder to look in"]),
    "settings": ("open the settings", "", {}, ["the page to open"]),
    "cd": ("change folder", "cd Documents", {}, ["the folder to go to"]),
    "cat": ("show what is in a file", "cat notes.txt", {"n": "number the lines"}, ["the file to read", "and this one"]),
    "less": ("read a long file, q to leave", "less notes.txt", {}, ["the file to read"]),
    "head": ("show the first lines", "head notes.txt", {"n": "how many lines"}, ["the file to read"]),
    "tail": ("show the last lines", "tail notes.txt", {"n": "how many lines", "f": "and keep watching"}, ["the file to read"]),
    "mkdir": ("make a folder", "mkdir lab", {"p": "and its parent folders"}, ["the name of the new folder"]),
    "touch": ("make an empty file", "touch new.txt", {}, ["the name of the file"]),
    "echo": ("repeat words back", "echo hello", {"n": "without a new line"}, ["words to repeat"]),
    "cp": ("copy", "cp notes.txt lab", {"r": "folders and all they hold", "i": "ask before replacing"}, ["what to copy", "where to put the copy"]),
    "mv": ("move or rename", "mv notes.txt lab", {"i": "ask before replacing"}, ["what to move", "where to, or its new name"]),
    "rm": ("delete for good, there is no trash", "rm old.txt", {"r": "a folder and everything in it", "f": "without asking", "i": "ask about each one"}, ["what to delete"]),
    "rmdir": ("delete an empty folder", "rmdir lab", {}, ["the empty folder"]),
    "grep": ("find lines with a word", "grep tree notes.txt", {"i": "capitals or not", "n": "with line numbers", "r": "in every file below", "v": "lines without it"}, ["the word to find", "the file to search"]),
    "find": ("look for files", "find . -name '*.txt'", {"name": "called this", "type": "only files (f) or folders (d)"}, ["where to start"]),
    "wc": ("count", "ls | wc -l", {"l": "only lines", "w": "only words"}, ["the file to count"]),
    "sort": ("put lines in order", "sort notes.txt", {"r": "backwards", "n": "by number", "u": "each line once"}, ["the file to sort"]),
    "uniq": ("drop repeated lines", "sort notes.txt | uniq", {"c": "with a count"}, ["the file to read"]),
    "ps": ("list running programs", "ps aux", {}, ["which programs"]),
    "top": ("watch what is running, q to leave", "top", {}, []),
    "kill": ("stop a program", "kill 2957", {"9": "by force"}, ["the number of the program"]),
    "nano": ("edit a file here", "nano notes.txt", {}, ["the file to edit"]),
    "man": ("read a command's manual, q to leave", "man ls", {}, ["the command to explain"]),
    "sudo": ("do this as the administrator", "sudo apt update", {}, []),
    "apt": ("install and update software", "sudo apt install htop", {"y": "without asking"}, ["what to do", "the package"]),
    "pacman": ("install and update software", "sudo pacman -S htop", {"S": "install", "Syu": "update everything", "R": "remove", "Q": "what is installed"}, ["the package"]),
    "omarchy": ("change and update Omarchy", "omarchy update", {}, ["what to do"]),
    "ping": ("check that a computer answers", "ping ubuntu.com", {"c": "how many times"}, ["the computer to ask"]),
    "ssh": ("open a shell on another computer", "ssh me@server", {"p": "on this port"}, ["who and where"]),
    "nmcli": ("control the network", "nmcli device wifi list", {}, ["which part", "what to do", "the network"]),
    "df": ("show free space", "df -h", {"h": "easy to read"}, ["the disk"]),
    "du": ("show how big things are", "du -sh *", {"s": "only the total", "h": "easy to read"}, ["the folder to measure"]),
    "chmod": ("change who may use a file", "chmod +x run.sh", {"R": "and everything below"}, ["what to allow", "the file"]),
    "git": ("keep versions of your work", "git status", {}, ["what to do"]),
    "systemctl": ("control background services", "systemctl status cups", {}, ["what to do", "the service"]),
    "clear": ("empty the window", "clear", {}, []),
    "exit": ("leave the shell", "exit", {}, []),
    "help": ("list the shell's own commands", "help", {}, []),
}
JOINERS = {
    "|": "send the result on to",
    ">": "save the result in, replacing it",
    ">>": "add the result to the end of",
    "<": "read from this file",
    "&&": "then, if that worked",
    "||": "or, if that failed",
    ";": "then",
    "&": "in the background",
}
_TOKEN = re.compile(r"\"[^\"]*\"?|'[^']*'?|>>|&&|\|\||[|><;&]|(?:\\.|[^\s|><;&\"'])+")
_PREFIXES = {"sudo", "time", "nice", "nohup"}
RISKY = {"rm", "dd", "mkfs", "shred", "wipefs"}


def split(line):
    return _TOKEN.findall(line)


@lru_cache(maxsize=512)
def whatis(name):
    """The first line of a command's manual, for commands not in the list above."""
    if not re.fullmatch(r"[\w.+-]+", name):
        return None
    try:
        answer = subprocess.run(["whatis", "-l", "--", name], capture_output=True, text=True,
                                timeout=1, check=False).stdout
    except (OSError, subprocess.TimeoutExpired):
        return None
    first = answer.split("\n", 1)[0]
    return first.partition(" - ")[2].strip() or None


def _flag(word, known):
    if word.startswith("--"):
        return word[2:].partition("=")[0].replace("-", " ")
    body = word[1:]
    if body in known:
        return known[body]
    return ", ".join(known.get(letter, f"see man, -{letter}") for letter in body)


def explain(line, exists=lambda name: True, describe=whatis):
    """A list of (word, meaning, is it risky) for a command line."""
    out = []
    command, place, start, into_file = None, 0, True, False
    for word in split(line):
        risky = False
        if word in JOINERS:
            meaning = JOINERS[word]
            into_file = word in (">", ">>", "<")
            start = start and into_file if into_file else True
        elif into_file:
            meaning, into_file = "this file", False
        elif start:
            command, place = COMMANDS.get(word), 0
            start = word in _PREFIXES
            risky = word in RISKY
            if command:
                meaning = command[0]
            elif not exists(word):
                meaning = "not a command here"
            else:
                meaning = describe(word) or "runs this program"
        elif word.startswith("-") and len(word) > 1:
            meaning = _flag(word, command[2] if command else {})
        else:
            names = command[3] if command else []
            meaning = names[min(place, len(names) - 1)] if names else ""
            place += 1
            meaning = {"..": "one folder up", "~": "your home folder", ".": "this folder"}.get(word, meaning)
        out.append((word, meaning, risky))
    return out
