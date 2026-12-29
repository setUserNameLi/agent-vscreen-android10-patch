#!/usr/bin/env python3
# Stage 1: main-display mode toggle + frame source substitution in VScreenDisplay (classes6.dex)
import re, sys

P = 'bak3/com/kilon/agentvscreen/core/VScreenDisplay.smali'
s = open(P).read()

CLS = 'Lcom/kilon/agentvscreen/core/VScreenDisplay;'
W = 0  # patches applied counter

# ---------- 1) static fields ----------
if 'mmCacheAt:J' not in s:
    anchor = '.field public static final DEFAULT_FRAME_INTERVAL_MS:J'
    i = s.index(anchor)
    e = s.index('\n', i) + 1
    fields = (
        '.field private static mmCache:Z\n'
        '.field private static mmCacheAt:J\n'
        '.field private static mfCache:Landroid/graphics/Bitmap;\n'
        '.field private static mfCacheAt:J\n'
    )
    s = s[:e] + fields + s[e:]
    W += 1

# ---------- 2) helper methods appended at EOF ----------
HELPERS = '''
.method private final mainMode()Z
    .registers 7

    sget-wide v0, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mmCacheAt:J

    invoke-static {}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v2

    sub-long v2, v2, v0

    const-wide/16 v4, 0x3e8

    cmp-long v0, v2, v4

    if-gez v0, :cond_mm_refresh

    sget-boolean v0, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mmCache:Z

    return v0

    :cond_mm_refresh
    invoke-static {}, Landroid/app/ActivityThread;->currentApplication()Landroid/app/Application;

    move-result-object v0

    if-eqz v0, :cond_mm_off

    invoke-virtual {v0}, Landroid/app/Application;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v0

    const-string v1, "vscreen_main_mode"

    invoke-static {v0, v1}, Landroid/provider/Settings$Global;->getString(Landroid/content/ContentResolver;Ljava/lang/String;)Ljava/lang/String;

    move-result-object v1

    if-eqz v1, :cond_mm_off

    const-string v2, "1"

    invoke-virtual {v1, v2}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v3

    sput-boolean v3, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mmCache:Z

    invoke-static {}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v4

    sput-wide v4, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mmCacheAt:J

    return v3

    :cond_mm_off
    const/4 v3, 0x0

    sput-boolean v3, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mmCache:Z

    invoke-static {}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v4

    sput-wide v4, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mmCacheAt:J

    return v3
.end method

.method private final mainFrame()Landroid/graphics/Bitmap;
    .registers 9

    .catchall {:try_mf_start .. :try_mf_end} :catchall_mf

    sget-wide v0, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mfCacheAt:J

    invoke-static {}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v2

    sub-long v2, v2, v0

    const-wide/16 v4, 0x190

    cmp-long v0, v2, v4

    if-gez v0, :cond_mf_refresh

    sget-object v0, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mfCache:Landroid/graphics/Bitmap;

    if-eqz v0, :cond_mf_refresh

    return-object v0

    :cond_mf_refresh
    :try_mf_start
    const/4 v0, 0x3

    new-array v0, v0, [Ljava/lang/String;

    const/4 v1, 0x0

    const-string v2, "screencap"

    aput-object v2, v0, v1

    const/4 v1, 0x1

    const-string v2, "-p"

    aput-object v2, v0, v1

    const/4 v1, 0x2

    const-string v2, "/data/local/tmp/.vsmain.png"

    aput-object v2, v0, v1

    sget-object v1, Lcom/kilon/agentvscreen/core/VScreenShell;->INSTANCE:Lcom/kilon/agentvscreen/core/VScreenShell;

    const-wide/16 v2, 0x1f40

    invoke-virtual {v1, v0, v2, v3}, Lcom/kilon/agentvscreen/core/VScreenShell;->run([Ljava/lang/String;J)Lcom/kilon/agentvscreen/host/ShizukuManager$ProcessResult;

    move-result-object v1

    new-instance v2, Ljava/io/File;

    const-string v3, "/data/local/tmp/.vsmain.png"

    invoke-direct {v2, v3}, Ljava/io/File;-><init>(Ljava/lang/String;)V

    invoke-static {v2}, Landroid/graphics/BitmapFactory;->decodeFile(Ljava/lang/String;)Landroid/graphics/Bitmap;

    move-result-object v0

    invoke-virtual {v2}, Ljava/io/File;->delete()Z

    if-eqz v0, :cond_mf_fail

    sput-object v0, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mfCache:Landroid/graphics/Bitmap;

    invoke-static {}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v2

    sput-wide v2, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mfCacheAt:J

    return-object v0

    :cond_mf_fail
    :try_mf_end
    goto :goto_mf_cache

    :catchall_mf
    move-exception v7

    :goto_mf_cache
    sget-object v0, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mfCache:Landroid/graphics/Bitmap;

    return-object v0
.end method
'''
if 'mainFrame()Landroid/graphics/Bitmap;' not in s:
    s = s.rstrip() + '\n' + HELPERS
    W += 1

# ---------- 3) early-return blocks ----------
def find_method(src, sig):
    m = re.search(r'\.method [^\n]*' + re.escape(sig) + r'\n', src)
    return m

def insert_block(src, sig, block, name):
    global W
    m = find_method(src, sig)
    assert m, 'method not found: ' + sig
    # find first instruction line after .registers, skipping whole .annotation blocks
    pos = m.end()
    in_annot = 0
    while True:
        eol = src.index('\n', pos)
        line = src[pos:eol].strip()
        if line.startswith('.annotation'):
            in_annot += 1
        elif line.startswith('.end annotation'):
            in_annot -= 1
        elif line and in_annot == 0 and not line.startswith('.') and not line.startswith('#'):
            break
        pos = eol + 1
    lab = ':cond_main_%s' % name
    blk = block.replace('<LAB>', lab)
    src = src[:pos] + blk + src[pos:]
    W += 1
    return src

BITMAP_BLOCK = '''    move-object/from16 v0, p0

    invoke-virtual {v0}, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mainMode()Z

    move-result v1

    if-eqz v1, <LAB>

    invoke-virtual {v0}, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mainFrame()Landroid/graphics/Bitmap;

    move-result-object v1

    if-eqz v1, <LAB>

    return-object v1

    <LAB>
'''

PAIR_BLOCK = '''    move-object/from16 v0, p0

    invoke-virtual {v0}, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mainMode()Z

    move-result v4

    if-eqz v4, <LAB>

    invoke-virtual {v0}, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mainFrame()Landroid/graphics/Bitmap;

    move-result-object v4

    if-eqz v4, <LAB>

    new-instance v1, Lkotlin/Pair;

    const-wide/16 v2, 0x0

    invoke-static {v2, v3}, Ljava/lang/Long;->valueOf(J)Ljava/lang/Long;

    move-result-object v2

    invoke-direct {v1, v4, v2}, Lkotlin/Pair;-><init>(Ljava/lang/Object;Ljava/lang/Object;)V

    return-object v1

    <LAB>
'''

TRUE_BLOCK = '''    move-object/from16 v0, p0

    invoke-virtual {v0}, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mainMode()Z

    move-result v1

    if-eqz v1, <LAB>

    const/4 v1, 0x1

    return v1

    <LAB>
'''

TIME_BLOCK = '''    move-object/from16 v0, p0

    invoke-virtual {v0}, Lcom/kilon/agentvscreen/core/VScreenDisplay;->mainMode()Z

    move-result v1

    if-eqz v1, <LAB>

    invoke-static {}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v0

    return-wide v0

    <LAB>
'''

# PAIR needs v0..v3; ensure registers >= (locals 4 + params)
def ensure_registers(src, sig, min_locals):
    m = find_method(src, sig)
    assert m
    start = m.start()
    reg_line_m = re.search(r'\.registers (\d+)', src[m.end():m.end()+400])
    n = int(reg_line_m.group(1))
    # count params from signature (rough): objects/arrays/longs
    params = re.search(r'\(([^)]*)\)', sig).group(1)
    cnt = 0
    for ch in params:
        cnt += 1  # one register
        if ch in 'JD':
            cnt += 1
    need = min_locals + cnt
    if n < need:
        src = src[:m.end()] + src[m.end():].replace('.registers %d' % n, '.registers %d' % need, 1)
    return src

for sig in ['latestUsableWithVersion()Lkotlin/Pair;', 'latestWithVersion()Lkotlin/Pair;']:
    s = ensure_registers(s, sig, 5)
    s = insert_block(s, sig, PAIR_BLOCK, sig.split('(')[0])

for sig in ['getLatest()Landroid/graphics/Bitmap;',
            'awaitFrameAfter(JJ)Landroid/graphics/Bitmap;',
            'awaitUsableFrame(J)Landroid/graphics/Bitmap;']:
    s = insert_block(s, sig, BITMAP_BLOCK, sig.split('(')[0])

s = insert_block(s, 'awaitNewFrame(JJZ)Z', TRUE_BLOCK, 'awaitNewFrame')
s = insert_block(s, 'getLatestCaptureAtMs()J', TIME_BLOCK, 'captureAt')

open(P, 'w').write(s)
print('patches applied:', W)
print('mainMode methods:', s.count('.method private final mainMode'), s.count('.method private final mainFrame'))
print('early blocks:', len(re.findall(r':cond_main_', s)))
