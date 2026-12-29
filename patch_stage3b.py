#!/usr/bin/env python3
# Stage 3 v2: route input/launch to display 0 in main mode; allow display-0 injection in the service.
import re

MM_FIELDS = ['ssCache', 'dsCache']

def mm_helper(cls):  # cls like 'Lcom/kilon/agentvscreen/core/VScreenShell;'
    F = 'mm'  # per-class unique field name passed below
    return None  # unused; helpers built inline

def build_helper(cls, field):
    C = cls
    body = f'''
.method public static mainModeOn()Z
    .registers 7

    sget-wide v0, {C}->{field}At:J

    invoke-static {{}}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v2

    sub-long v2, v2, v0

    const-wide/16 v4, 0x3e8

    cmp-long v0, v2, v4

    if-gez v0, :cond_{field}_refresh

    sget-boolean v0, {C}->{field}:Z

    return v0

    :cond_{field}_refresh
    invoke-static {{}}, Landroid/app/ActivityThread;->currentApplication()Landroid/app/Application;

    move-result-object v0

    if-eqz v0, :cond_{field}_off

    invoke-virtual {{v0}}, Landroid/app/Application;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v0

    const-string v1, "vscreen_main_mode"

    invoke-static {{v0, v1}}, Landroid/provider/Settings$Global;->getString(Landroid/content/ContentResolver;Ljava/lang/String;)Ljava/lang/String;

    move-result-object v1

    if-eqz v1, :cond_{field}_off

    const-string v2, "1"

    invoke-virtual {{v1, v2}}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v3

    sput-boolean v3, {C}->{field}:Z

    invoke-static {{}}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v4

    sput-wide v4, {C}->{field}At:J

    return v3

    :cond_{field}_off
    const/4 v3, 0x0

    sput-boolean v3, {C}->{field}:Z

    invoke-static {{}}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v4

    sput-wide v4, {C}->{field}At:J

    return v3
.end method
'''
    # NOTE: {{}} above are literal braces for invoke-static {} — f-string escapes
    return body

def insert_before_first_insn(s, sig, block):
    m = re.search(r'\.method [^\n]*' + re.escape(sig) + r'\n', s)
    assert m, sig
    pos = m.end()
    in_annot = 0
    while True:
        eol = s.index('\n', pos)
        line = s[pos:eol].strip()
        if line.startswith('.annotation'): in_annot += 1
        elif line.startswith('.end annotation'): in_annot -= 1
        elif line and in_annot == 0 and not line.startswith('.') and not line.startswith('#'):
            break
        pos = eol + 1
    return s[:pos] + block + s[pos:]

def add_fields(s, field):
    if field + 'At:J' in s:
        return s, 0
    m = re.search(r'\n\.method[^\n]*', s)
    anchor = m.start() + 1
    s = s[:anchor] + f'.field private static {field}:Z\n.field private static {field}At:J\n\n' + s[anchor:]
    return s, 1

ROUTE_TMPL = '''    invoke-static {{}}, {CLS}->mainModeOn()Z

    move-result v0

    if-eqz v0, :cond_rt_{KEY}

    if-lez p1, :cond_rt_{KEY}

    const/16 p1, 0x0

    :cond_rt_{KEY}

'''

# ---------- VScreenShell ----------
P1 = 'bak3/com/kilon/agentvscreen/core/VScreenShell.smali'
C1 = 'Lcom/kilon/agentvscreen/core/VScreenShell;'
s = open(P1).read()
w = 0
s, n = add_fields(s, 'ssCache'); w += n
if 'mainModeOn()Z' not in s:
    s = s.rstrip() + '\n' + build_helper(C1, 'ssCache') ; w += 1
sigs = [
    'bringToFront(II)Z',
    'drag(IIIIIII)Lcom/kilon/agentvscreen/core/VScreenShell$Outcome;',
    'key(ILjava/lang/String;)Lcom/kilon/agentvscreen/core/VScreenShell$Outcome;',
    'keyWithMethod(ILjava/lang/String;)Lcom/kilon/agentvscreen/core/VScreenShell$KeyResult;',
    'launch(ILjava/lang/String;Ljava/lang/String;Lcom/kilon/agentvscreen/core/VScreenShell$LaunchMode;Ljava/util/List;)Lcom/kilon/agentvscreen/core/VScreenShell$Outcome;',
    'swipe(IIIIII)Lcom/kilon/agentvscreen/core/VScreenShell$Outcome;',
    'tap(IIII)Lcom/kilon/agentvscreen/core/VScreenShell$Outcome;',
]
for i, sig in enumerate(sigs):
    if 'cond_rt_ss%d' % i in s:
        continue
    blk = ROUTE_TMPL.replace('{{}}', '{}').replace('{CLS}', C1).replace('{KEY}', 'ss%d' % i)
    s = insert_before_first_insn(s, sig, blk); w += 1
open(P1, 'w').write(s)
print('VScreenShell patches:', w)

# ---------- VScreenDisplayService ----------
P2 = 'bak3/com/kilon/agentvscreen/core/VScreenDisplayService.smali'
C2 = 'Lcom/kilon/agentvscreen/core/VScreenDisplayService;'
s2 = open(P2).read()
w2 = 0
s2, n = add_fields(s2, 'dsCache'); w2 += n
if 'mainModeOn()Z' not in s2:
    s2 = s2.rstrip() + '\n' + build_helper(C2, 'dsCache'); w2 += 1
m = re.search(r'\.method private final mayInject\(I\)Z\n', s2)
assert m
blk = '''    if-nez p1, :cond_mi_skip

    invoke-static {}, Lcom/kilon/agentvscreen/core/VScreenDisplayService;->mainModeOn()Z

    move-result v0

    if-eqz v0, :cond_mi_skip

    const/4 v0, 0x1

    return v0

    :cond_mi_skip

'''
if 'cond_mi_skip' not in s2:
    # insert before first instruction
    pos = m.end()
    in_annot = 0
    while True:
        eol = s2.index('\n', pos)
        line = s2[pos:eol].strip()
        if line.startswith('.annotation'): in_annot += 1
        elif line.startswith('.end annotation'): in_annot -= 1
        elif line and in_annot == 0 and not line.startswith('.') and not line.startswith('#'):
            break
        pos = eol + 1
    s2 = s2[:pos] + blk + s2[pos:]; w2 += 1
open(P2, 'w').write(s2)
print('VScreenDisplayService patches:', w2)
