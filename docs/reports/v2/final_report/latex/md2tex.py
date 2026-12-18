import re, sys
src, out = sys.argv[1], sys.argv[2]
L = open(src, encoding="utf-8").read().splitlines()

def esc(s):
    s = s.replace("\\", "\x00")
    for a, b in [("&", r"\&"), ("%", r"\%"), ("$", r"\$"), ("#", r"\#"), ("_", r"\_"),
                 ("{", r"\{"), ("}", r"\}"), ("~", r"\textasciitilde{}"), ("^", r"\textasciicircum{}")]:
        s = s.replace(a, b)
    s = s.replace("\x00", r"\textbackslash{}")
    s = s.replace("s̃", r"$\tilde{s}$")
    return s

def inline(s):
    parts = re.split(r"(`[^`]+`)", s)
    o = []
    for p in parts:
        if p.startswith("`") and p.endswith("`") and len(p) > 1:
            c = esc(p[1:-1])
            if len(p) > 25: c = c.replace("/", "/\\allowbreak{}").replace(r"\_", r"\_\allowbreak{}")
            o.append(r"\texttt{" + c + "}")
        else:
            t = esc(p)
            t = re.sub(r"(https?://[^\s]+?)(\.?)(\s|$)", lambda m: r"\url{" + m.group(1).replace(r"\_", "_") + "}" + m.group(2) + m.group(3), t)
            t = re.sub(r"\*\*(.+?)\*\*", r"\\textbf{\1}", t)
            t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"\\textit{\1}", t)
            t = re.sub(r'"([^"]+)"', r"``\1''", t)
            o.append(t)
    # bold spanning code: rerun bold on joined
    j = "".join(o)
    j = re.sub(r"\*\*(.+?)\*\*", r"\\textbf{\1}", j)
    return j

# hand-written display math for the two code blocks
MATH = {
 0: r"""\begin{align*}
a_{i,t} &= \tilde{s}_{i,t} - \operatorname{mean}_j \tilde{s}_{j,t}\\
w_{i,t} &= \frac{a_{i,t}}{\sum_j |a_{j,t}|}
\end{align*}""",
 1: r"""\begin{align*}
r_{i,t+1} &= \frac{C_{t+1}}{C_t} - 1\\
\mathrm{PnL}_{t+1} &= \sum_i w_{i,t}\, r_{i,t+1}\\
\text{lợi suất/năm} &= 252 \cdot \operatorname{mean}(\mathrm{PnL}), \qquad
\text{Sharpe} = \sqrt{252}\,\frac{\operatorname{mean}(\mathrm{PnL})}{\operatorname{std}(\mathrm{PnL})}
\end{align*}""",
}

def table(rows, cap):
    hdr = [c.strip() for c in rows[0].strip().strip("|").split("|")]
    body = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows[2:]]
    n = len(hdr)
    lens = [max(len(r[k]) if k < len(r) else 0 for r in body) for k in range(n)]
    wide = [k for k in range(n) if lens[k] > (40 if k == 0 else 24)]
    spec = []
    for k in range(n):
        if k in wide: spec.append(r">{\raggedright\arraybackslash}X")
        elif k == 0: spec.append("l")
        else: spec.append("c")
    o = [r"\begin{table}[H]", r"\centering", r"\small" if n <= 5 else r"\footnotesize"]
    if n >= 7: o.append(r"\setlength{\tabcolsep}{3pt}")
    if cap: o.append(r"\caption{" + inline(cap) + "}")
    if wide:
        o.append(r"\begin{tabularx}{\linewidth}{" + "".join(spec) + "}")
    else:
        o.append(r"\begin{adjustbox}{max width=\linewidth}")
        o.append(r"\begin{tabular}{" + "".join(spec) + "}")
    o.append(r"\toprule")
    def head(h):
        if not h: return ""
        w = inline(h).split(" ")
        if len(h) > 12 and len(w) > 1 and not wide:
            k = (len(w) + 1) // 2
            return r"\thead{" + " ".join(w[:k]) + r"\\{} " + " ".join(w[k:]) + "}"
        return r"\textbf{" + inline(h) + "}"
    o.append(" & ".join(head(h) for h in hdr) + r" \\")
    o.append(r"\midrule")
    for r in body:
        r = (r + [""] * n)[:n]
        o.append(" & ".join(inline(c) for c in r) + r" \\")
    o.append(r"\bottomrule")
    if wide: o.append(r"\end{tabularx}")
    else: o += [r"\end{tabular}", r"\end{adjustbox}"]
    o.append(r"\end{table}")
    return "\n".join(o)

O = []; i = 0; code_n = 0; list_stack = []
def close_lists():
    while list_stack: O.append(r"\end{" + list_stack.pop() + "}")
while i < len(L):
    l = L[i]
    if l.startswith("<!--"): i += 1; continue
    m = re.match(r"^(#{1,3}) (.*)", l)
    if m:
        close_lists()
        lvl, t = len(m.group(1)), m.group(2)
        if t.startswith("Phụ lục"):
            O.append(r"\appendix"); O.append(r"\section{" + inline(re.sub(r"^Phụ lục A\.\s*", "", t)) + "}")
        else:
            t = re.sub(r"^\d+(\.\d+)*\.?\s+", "", t)
            O.append("\\" + ["section", "subsection", "subsubsection"][lvl - 1] + "{" + inline(t) + "}")
        i += 1; continue
    if l.startswith("```"):
        close_lists(); j = i + 1
        while not L[j].startswith("```"): j += 1
        O.append(MATH[code_n]); code_n += 1; i = j + 1; continue
    if l.startswith("|"):
        close_lists(); rows = []
        while i < len(L) and L[i].startswith("|"): rows.append(L[i]); i += 1
        cap = None; k = i
        while k < len(L) and L[k].strip() == "": k += 1
        if k < len(L) and re.match(r"^\*Bảng \d+\.", L[k]):
            cap = re.sub(r"^\*Bảng \d+\.\s*", "", L[k].strip())[:-1]; i = k + 1
        O.append(table(rows, cap)); continue
    m = re.match(r"^!\[(.*)\]\((.*)\)", l)
    if m:
        close_lists()
        cap = re.sub(r"^Hình \d+\.\s*", "", m.group(1))
        O += [r"\begin{figure}[H]", r"\centering", r"\includegraphics[width=0.95\linewidth]{" + m.group(2) + "}",
              r"\caption{" + inline(cap) + "}", r"\end{figure}"]
        i += 1; continue
    m = re.match(r"^(\s*)([-*]|\d+\.) (.*)", l)
    if m:
        env = "enumerate" if m.group(2)[0].isdigit() else "itemize"
        if not list_stack or list_stack[-1] != env:
            close_lists(); O.append(r"\begin{" + env + "}"); list_stack.append(env)
        O.append(r"\item " + inline(m.group(3))); i += 1; continue
    if l.strip() == "":
        close_lists(); O.append(""); i += 1; continue
    close_lists(); O.append(inline(l)); i += 1
close_lists()
open(out, "w", encoding="utf-8").write("\n".join(O) + "\n")
