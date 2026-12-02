' Hidden launcher for autologin.py (plan section 26).
'
' Responsibility: HIDDEN START ONLY.
'   - no log redirection     -> autologin.py writes autologin.log itself. The old
'                               ">> autologin.log 2>&1" was a second writer: it
'                               mixed GBK cmd output into a UTF-8 log, held the
'                               handle across rotate_log(), and needed no chcp.
'   - no business judgement  -> the script decides everything.
'   - no hardcoded paths     -> interpreter resolution is delegated to
'                               resolve_python.bat in the same folder
'                               (single source of truth, plan section 25:
'                                project .venv -> python_path.txt -> system py).
'                               The only fallback here is the launcher on PATH.
'   - ASCII only, no chcp    -> nothing is printed, so no code page games.
'
' Usage:  wscript run_hidden.vbs [args for autologin.py]
Option Explicit

Dim fso, sh, base, root, q, resolver, cmd, tmp, ts, v, py, pyq, script, extra, a, runCmd

q = Chr(34)
Set fso = CreateObject("Scripting.FileSystemObject")
Set sh  = CreateObject("WScript.Shell")
base  = fso.GetParentFolderName(WScript.ScriptFullName)

' --- 1) interpreter: ask resolve_python.bat for the windowless flavour --------
py = ""
resolver = fso.BuildPath(base, "resolve_python.bat")
If fso.FileExists(resolver) Then
    tmp = fso.BuildPath(fso.GetSpecialFolder(2), "ca_resolve_python.tmp")
    v = ""
    On Error Resume Next
    cmd = "cmd /c " & q & q & resolver & q & " pyw --print > " & q & tmp & q & q
    sh.Run cmd, 0, True
    If fso.FileExists(tmp) Then
        Set ts = fso.OpenTextFile(tmp, 1)
        If Not ts.AtEndOfStream Then v = Trim(ts.ReadLine())
        ts.Close
        fso.DeleteFile tmp, True
    End If
    If Err.Number <> 0 Then Err.Clear
    On Error GoTo 0
    If Len(v) > 0 Then py = v
End If

' 2) last resort only: the launcher on PATH - never an absolute machine path
If py = "" Then py = "py -3"

' --- quote the interpreter (a command name like "py -3" must stay unquoted) ---
If InStr(py, "\") > 0 Then
    pyq = q & py & q
Else
    pyq = py
End If

' --- 3) launch hidden. Arguments are quoted one by one (spaces used to break) -
root = fso.GetParentFolderName(base)
script = q & fso.BuildPath(fso.BuildPath(root, "src"), "autologin.py") & q
extra = ""
For Each a In WScript.Arguments
    extra = extra & " " & q & a & q
Next

runCmd = "cmd /c " & q & pyq & " -E " & script & extra & q
sh.CurrentDirectory = base
sh.Run runCmd, 0, False
