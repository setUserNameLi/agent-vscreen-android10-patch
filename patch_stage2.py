#!/usr/bin/env python3
# Stage 2: a11y window source fallback for Android 10 + main-mode display routing
# in VScreenAccessibilityService (classes3.dex / bak1)
import re

P = 'bak1/com/kilon/agentvscreen/host/VScreenAccessibilityService.smali'
s = open(P).read()
W = 0

# ---------- 1) static cache fields ----------
if 'amCacheAt:J' not in s:
    anchor = s.index('.method public constructor <init>()V')
    fields = (
        '.field private static amCache:Z\n'
        '.field private static amCacheAt:J\n\n'
    )
    s = s[:anchor] + fields + s[anchor:]
    W += 1

# ---------- 2) mainModeOn() static helper ----------
HELPER = '''
.method public static mainModeOn()Z
    .registers 7

    sget-wide v0, Lcom/kilon/agentvscreen/host/VScreenAccessibilityService;->amCacheAt:J

    invoke-static {}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v2

    sub-long v2, v2, v0

    const-wide/16 v4, 0x3e8

    cmp-long v0, v2, v4

    if-gez v0, :cond_am_refresh

    sget-boolean v0, Lcom/kilon/agentvscreen/host/VScreenAccessibilityService;->amCache:Z

    return v0

    :cond_am_refresh
    invoke-static {}, Landroid/app/ActivityThread;->currentApplication()Landroid/app/Application;

    move-result-object v0

    if-eqz v0, :cond_am_off

    invoke-virtual {v0}, Landroid/app/Application;->getContentResolver()Landroid/content/ContentResolver;

    move-result-object v0

    const-string v1, "vscreen_main_mode"

    invoke-static {v0, v1}, Landroid/provider/Settings$Global;->getString(Landroid/content/ContentResolver;Ljava/lang/String;)Ljava/lang/String;

    move-result-object v1

    if-eqz v1, :cond_am_off

    const-string v2, "1"

    invoke-virtual {v1, v2}, Ljava/lang/String;->equals(Ljava/lang/Object;)Z

    move-result v3

    sput-boolean v3, Lcom/kilon/agentvscreen/host/VScreenAccessibilityService;->amCache:Z

    invoke-static {}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v4

    sput-wide v4, Lcom/kilon/agentvscreen/host/VScreenAccessibilityService;->amCacheAt:J

    return v3

    :cond_am_off
    const/4 v3, 0x0

    sput-boolean v3, Lcom/kilon/agentvscreen/host/VScreenAccessibilityService;->amCache:Z

    invoke-static {}, Landroid/os/SystemClock;->elapsedRealtime()J

    move-result-wide v4

    sput-wide v4, Lcom/kilon/agentvscreen/host/VScreenAccessibilityService;->amCacheAt:J

    return v3
.end method
'''
if 'mainModeOn()Z' not in s:
    s = s.rstrip() + '\n' + HELPER
    W += 1

# ---------- 3) main-mode routing at top of rootNodesForDisplay ----------
m = re.search(r'\.method public final rootNodesForDisplay\(I\)Ljava/util/List;\n', s)
assert m
pos = m.end()
# skip to first instruction, skipping whole .annotation blocks
in_annot = 0
while True:
    eol = s.index('\n', pos)
    line = s[pos:eol].strip()
    if line.startswith('.annotation'):
        in_annot += 1
    elif line.startswith('.end annotation'):
        in_annot -= 1
    elif line and in_annot == 0 and not line.startswith('.') and not line.startswith('#'):
        break
    pos = eol + 1
ROUTE = '''    invoke-static {}, Lcom/kilon/agentvscreen/host/VScreenAccessibilityService;->mainModeOn()Z

    move-result v0

    if-eqz v0, :cond_mm2_keep

    if-lez p1, :cond_mm2_keep

    const/4 p1, 0x0

    :cond_mm2_keep

'''
if 'cond_mm2_keep' not in s:
    s = s[:pos] + ROUTE + s[pos:]
    W += 1

# ---------- 4) window-source fallback ----------
OLD = '''    invoke-virtual {p0}, Lcom/kilon/agentvscreen/host/VScreenAccessibilityService;->getWindowsOnAllDisplays()Landroid/util/SparseArray;

    move-result-object v2
'''
NEW = '''.catchall {:try_wo_start .. :try_wo_end} :catch_wo

    :try_wo_start
    invoke-virtual {p0}, Lcom/kilon/agentvscreen/host/VScreenAccessibilityService;->getWindowsOnAllDisplays()Landroid/util/SparseArray;

    move-result-object v2

    :try_wo_end
    goto :goto_wo_done

    :catch_wo
    move-exception v6

    invoke-virtual {p0}, Lcom/kilon/agentvscreen/host/VScreenAccessibilityService;->getWindows()Ljava/util/List;

    move-result-object v2

    new-instance v5, Landroid/util/SparseArray;

    invoke-direct {v5}, Landroid/util/SparseArray;-><init>()V

    invoke-virtual {v5, p1, v2}, Landroid/util/SparseArray;->put(ILjava/lang/Object;)V

    move-object v2, v5

    :goto_wo_done
'''
if OLD in s:
    s = s.replace(OLD, NEW, 1)
    W += 1
else:
    print('WARN: window-source pattern not found — checking variant')
    # fallback: locate by single-line and patch with context search
    m2 = re.search(r'(    invoke-virtual \{p0\}, Lcom/kilon/agentvscreen/host/VScreenAccessibilityService;->getWindowsOnAllDisplays\(\)Landroid/util/SparseArray;\n\n    move-result-object v2\n)', s)
    assert m2, 'no variant found'
    s = s[:m2.start()] + NEW[NEW.index('.catchall'):] + s[m2.end():]
    W += 1

open(P, 'w').write(s)
print('stage2 patches:', W)
print('mainModeOn:', s.count('mainModeOn()Z'))
print('fallback:', ':catch_wo' in s, '| route:', ':cond_mm2_keep' in s)
