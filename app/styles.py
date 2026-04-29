def get_css():
    return """
<style>
/* ═══════════════════════════════════════════════════════════════
   FIAM — Unified Styles (sidebar redesigned theo ảnh 2)
   ═══════════════════════════════════════════════════════════════
   - Sidebar 240px dark navy #0F172A
   - Active highlight: xanh dương #3B82F6 (giống ảnh 2)
   - Logo: gradient teal xanh lá (giữ brand FIAM)
   - Heading nhóm: chữ xám nhỏ uppercase
   - Mục con: icon + chữ bình thường
   ═══════════════════════════════════════════════════════════════ */

@import url('https://fonts.googleapis.com/css2?family=Be+Vietnam+Pro:wght@300;400;500;600;700;800;900&display=swap');

/* ─── 1. CSS VARIABLES ─────────────────────────────────────── */
:root {
    /* Brand teal (cho logo + main content) */
    --teal:          #0bbf8a;
    --teal2:         #09a878;
    --teal3:         #078a63;
    --teal-light:    #e6f9f3;
    --teal-mid:      #d4f5eb;

    /* Sidebar active — xanh dương giống ảnh 2 */
    --sb-active:        #3B82F6;
    --sb-active-light:  #60A5FA;
    --sb-active-bg:     rgba(59, 130, 246, 0.18);
    --sb-active-bg-h:   rgba(59, 130, 246, 0.25);

    /* Dark accents */
    --dark:          #0a2218;
    --dark2:         #0d2d20;

    /* Semantic */
    --accent:        #f59e0b;
    --danger:        #ef4444;
    --warning:       #f97316;
    --success:       #10b981;
    --info:          #3b82f6;
    --purple:        #8b5cf6;

    /* Neutral */
    --border:        #d4ece4;
    --bg:            #f2fbf7;
    --text:          #0a1f14;
    --text-muted:    #4d6b5e;

    /* Sidebar dark navy (theo ảnh 2) */
    --sb-bg:         #0F172A;
    --sb-bg2:        #1E293B;
    --sb-text:       #CBD5E1;
    --sb-text-dim:   #64748B;
    --sb-heading:    #475569;
}

/* ─── 2. RESET & BASE ──────────────────────────────────────── */
* {
    box-sizing: border-box;
    font-family: 'Be Vietnam Pro', sans-serif !important;
}

.stApp {
    background: var(--bg) !important;
}

.block-container {
    padding: 12px 24px 24px !important;
    max-width: 100% !important;
}

/* ─── 3. HIDE STREAMLIT CHROME ─────────────────────────────── */
#MainMenu,
footer,
.stDeployButton,
[data-testid="stToolbar"],
[data-testid="stHeader"],
[data-testid="collapsedControl"],
[data-testid="stSidebarCollapseButton"],
button[kind="header"] {
    display: none !important;
}

[data-testid="stAppViewContainer"] > div:first-child {
    margin-top: 0 !important;
    padding-top: 0 !important;
}

/* ═══════════════════════════════════════════════════════════
   4. SIDEBAR (240px, dark navy, active xanh dương)
   ═══════════════════════════════════════════════════════════ */
section[data-testid="stSidebar"],
[data-testid="stSidebar"] {
    width: 240px !important;
    min-width: 240px !important;
    max-width: 240px !important;
    background: #0F172A !important;
    border-right: 1px solid rgba(148, 163, 184, 0.14) !important;
    display: block !important;
    visibility: visible !important;
    transform: translateX(0) !important;
}

[data-testid="stSidebar"][aria-expanded="false"] {
    display: block !important;
    transform: translateX(0) !important;
}

[data-testid="stSidebar"] > div {
    width: 240px !important;
    background: #0F172A !important;
    padding: 0 12px 14px 12px !important;
    overflow-x: hidden !important;
    padding-top: 0 !important;
}

/* Giảm gap giữa các element trong sidebar */
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
    gap: 2px !important;
}

/* ─── FIAM BRAND (đầu sidebar) — giữ gradient teal xanh lá ─── */
.sb-brand {
    display: flex;
    align-items: center;
    gap: 12px;

    padding: 6px 8px 12px !important;
    margin-bottom: 10px !important;
    border-bottom: 1px solid rgba(148, 163, 184, 0.12);

    transform: translateY(-35px) !important;
}
.sb-brand + * {
    margin-top: -24px !important;
}

.sb-brand-logo {
    width: 40px;
    height: 40px;
    border-radius: 10px;
    background: linear-gradient(135deg, var(--teal3), var(--teal));
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    box-shadow: 0 6px 16px rgba(11, 191, 138, 0.22);
}

.sb-brand-text {
    line-height: 1.1;
}

.sb-brand-name {
    color: #F8FAFC;
    font-size: 17px;
    font-weight: 800;
    letter-spacing: 0.3px;
}

.sb-brand-tag {
    color: var(--sb-text-dim);
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.2px;
    text-transform: uppercase;
    margin-top: 2px;
}

/* ─── HEADING NHÓM (HỆ THỐNG, AI & ANALYTICS...) ─── */
.sb-section-title {
    color: var(--sb-heading);
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 1.5px;
    text-transform: uppercase;
    padding: 14px 12px 6px;
    margin: 0;
}

/* ─── MENU BUTTON cơ sở ─── */
section[data-testid="stSidebar"] .stButton > button {
    width: 100% !important;
    height: 34px !important;

    display: flex !important;
    align-items: center !important;
    justify-content: flex-start !important;

    padding: 6px 12px !important;
    margin: 2px 0 !important;

    background: transparent !important;
    border: none !important;
    border-radius: 6px !important;

    color: #94A3B8 !important;
    font-size: 13px !important;
    font-weight: 500 !important;
    text-align: left !important;

    box-shadow: none !important;
    transition: all 0.15s ease !important;
}

/* Text trong button — kế thừa màu */
section[data-testid="stSidebar"] button p {
    margin: 0 !important;
    color: inherit !important;
    font-size: 13px !important;
}

/* HOVER */
section[data-testid="stSidebar"] .stButton > button:hover {
    background: rgba(255, 255, 255, 0.06) !important;
    color: #FFFFFF !important;
    transform: none !important;
}

section[data-testid="stSidebar"] .stButton > button:focus {
    box-shadow: none !important;
    outline: none !important;
}

/* ACTIVE — bar trái xanh dương + bg subtle */
section[data-testid="stSidebar"] .stButton > button[kind="primary"] {
    background: rgba(59, 130, 246, 0.15) !important;
    color: #60A5FA !important;
    font-weight: 600 !important;

    border-left: 3px solid #3B82F6 !important;
    border-radius: 0 6px 6px 0 !important;
    padding-left: 9px !important;
}

section[data-testid="stSidebar"] .stButton > button[kind="primary"]:hover {
    background: rgba(59, 130, 246, 0.22) !important;
    color: #93C5FD !important;
}

section[data-testid="stSidebar"] .stButton > button[kind="primary"] p {
    color: inherit !important;
    font-weight: 600 !important;
}

/* ─── HEADER NHÓM (button có key chứa "sb_group_") ─── */
section[data-testid="stSidebar"] button[key*="sb_group_"],
[data-testid="stSidebar"] button[key*="sb_group_"],
section[data-testid="stSidebar"] button[key*="group_"],
[data-testid="stSidebar"] button[key*="group_"] {
    color: #475569 !important;
    font-size: 10px !important;
    font-weight: 700 !important;
    letter-spacing: 1.5px !important;
    text-transform: uppercase !important;
    padding: 14px 12px 6px !important;
    min-height: auto !important;
    height: auto !important;
    background: transparent !important;
    cursor: pointer !important;
    border-left: none !important;
    border-radius: 4px !important;
}

section[data-testid="stSidebar"] button[key*="sb_group_"]:hover,
[data-testid="stSidebar"] button[key*="sb_group_"]:hover,
section[data-testid="stSidebar"] button[key*="group_"]:hover,
[data-testid="stSidebar"] button[key*="group_"]:hover {
    color: #94A3B8 !important;
    background: transparent !important;
}

section[data-testid="stSidebar"] button[key*="sb_group_"] p,
[data-testid="stSidebar"] button[key*="sb_group_"] p,
section[data-testid="stSidebar"] button[key*="group_"] p,
[data-testid="stSidebar"] button[key*="group_"] p {
    font-size: 10px !important;
    font-weight: 700 !important;
    letter-spacing: 1.5px !important;
    text-transform: uppercase !important;
    color: inherit !important;
}

/* ─── LOGOUT BUTTON (key="logout_main") ─── */
section[data-testid="stSidebar"] button[key="logout_main"],
[data-testid="stSidebar"] button[key="logout_main"] {
    background: rgba(255, 255, 255, 0.04) !important;
    background-color: rgba(255, 255, 255, 0.04) !important;
    border: 1px solid rgba(148, 163, 184, 0.15) !important;
    color: #CBD5E1 !important;
    justify-content: center !important;
    text-align: center !important;
    margin-top: 12px !important;
    text-transform: none !important;
    letter-spacing: normal !important;
    font-size: 13px !important;
    font-weight: 500 !important;
    border-left: 1px solid rgba(148, 163, 184, 0.15) !important;
    border-radius: 8px !important;
}

section[data-testid="stSidebar"] button[key="logout_main"]:hover,
[data-testid="stSidebar"] button[key="logout_main"]:hover {
    background: rgba(239, 68, 68, 0.1) !important;
    background-color: rgba(239, 68, 68, 0.1) !important;
    border-color: rgba(239, 68, 68, 0.3) !important;
    color: #fca5a5 !important;
}

section[data-testid="stSidebar"] button[key="logout_main"] p {
    color: inherit !important;
    font-weight: 500 !important;
    text-transform: none !important;
    letter-spacing: normal !important;
}

/* ─── DIVIDER trong sidebar ─── */
.sb-divider {
    height: 1px;
    background: rgba(148, 163, 184, 0.12);
    margin: 12px 4px 8px 4px;
}

/* ─── USER FOOTER ─── */
.sb-user {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 12px 10px;
    margin-top: 8px;
    background: rgba(0, 0, 0, 0.25);
    border: 1px solid rgba(148, 163, 184, 0.1);
    border-radius: 8px;
}

.sb-user-avatar {
    width: 36px;
    height: 36px;
    border-radius: 50%;
    background: linear-gradient(135deg, var(--teal3), var(--teal));
    color: white;
    font-size: 12px;
    font-weight: 700;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    box-shadow: 0 2px 6px rgba(11, 191, 138, 0.3);
}

.sb-user-info {
    min-width: 0;
    flex: 1;
}

.sb-user-name {
    font-size: 12px;
    font-weight: 600;
    color: #F8FAFC;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.sb-user-role {
    font-size: 10px;
    color: var(--sb-text-dim);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
    margin-top: 1px;
}

/* Ẩn hr/separator mặc định trong sidebar */
section[data-testid="stSidebar"] hr {
    display: none !important;
}

/* Spacing giữa element-container */
section[data-testid="stSidebar"] .element-container {
    margin-bottom: 0 !important;
}

/* BADGE (dùng cho menu badge số đếm) */
.badge {
    background: #EF4444;
    color: white;
    font-size: 10px;
    padding: 2px 6px;
    border-radius: 999px;
    margin-left: 6px;
}

/* ═══════════════════════════════════════════════════════════
   5. PAGE HEADER
   ═══════════════════════════════════════════════════════════ */
.page-title-wrap {
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    margin-bottom: 20px;
    padding-bottom: 14px;
    border-bottom: 1px solid var(--border);
}

.page-title {
    font-size: 24px;
    font-weight: 800;
    color: var(--text);
    letter-spacing: -0.5px;
    margin: 0;
}

.page-subtitle {
    font-size: 13px;
    color: var(--text-muted);
    margin-top: 4px;
}

.page-right-meta {
    display: flex;
    align-items: center;
    gap: 12px;
    font-size: 12px;
    color: var(--text-muted);
}

.page-right-meta .chip {
    background: white;
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 6px 12px;
    font-size: 11px;
    font-weight: 500;
    color: #475569;
    display: flex;
    align-items: center;
    gap: 6px;
}

/* ═══════════════════════════════════════════════════════════
   6. KPI CARDS
   ═══════════════════════════════════════════════════════════ */
.kpi-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 14px;
    margin-bottom: 18px;
}

.kpi-card {
    background: white;
    border-radius: 12px;
    padding: 18px;
    border: 1px solid var(--border);
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04);
    transition: transform 0.2s, box-shadow 0.2s;
    position: relative;
    overflow: hidden;
}

.kpi-card::before {
    content: "";
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 3px;
    background: var(--teal);
}

.kpi-card.red::before    { background: var(--danger); }
.kpi-card.orange::before { background: var(--accent); }
.kpi-card.blue::before   { background: var(--info); }
.kpi-card.purple::before { background: var(--purple); }

.kpi-card:hover {
    transform: translateY(-3px);
    box-shadow: 0 10px 24px rgba(11, 191, 138, 0.12);
    border-color: var(--teal);
}

.kpi-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 10px;
}

.kpi-icon {
    width: 40px;
    height: 40px;
    border-radius: 10px;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 20px;
}

.kpi-icon.green  { background: var(--teal-light); color: var(--teal3); }
.kpi-icon.red    { background: rgba(239, 68, 68, 0.1); color: var(--danger); }
.kpi-icon.orange { background: rgba(245, 158, 11, 0.12); color: var(--accent); }
.kpi-icon.blue   { background: rgba(59, 130, 246, 0.12); color: var(--info); }
.kpi-icon.purple { background: rgba(139, 92, 246, 0.12); color: var(--purple); }

.kpi-trend {
    font-size: 11px;
    font-weight: 700;
    padding: 3px 8px;
    border-radius: 12px;
}

.kpi-trend.up      { background: var(--teal-light); color: var(--teal3); }
.kpi-trend.down    { background: rgba(239, 68, 68, 0.1); color: var(--danger); }
.kpi-trend.neutral { background: #f1f5f9; color: #64748b; }

.kpi-label {
    font-size: 12px;
    color: var(--text-muted);
    font-weight: 500;
    margin-bottom: 4px;
}

.kpi-value {
    font-size: 28px;
    font-weight: 900;
    color: var(--text);
    line-height: 1.1;
    letter-spacing: -0.5px;
}

.kpi-sub {
    font-size: 11px;
    color: #8bbfaa;
    margin-top: 6px;
}

.kpi-sparkline {
    margin-top: 8px;
    height: 24px;
    opacity: 0.7;
}

.kpi-sparkline svg {
    width: 100%;
    height: 100%;
}

/* ═══════════════════════════════════════════════════════════
   7. MODEL PERFORMANCE BOX
   ═══════════════════════════════════════════════════════════ */
.model-perf {
    background: white;
    border-radius: 12px;
    padding: 18px 20px;
    border: 1px solid var(--border);
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04);
    margin-bottom: 14px;
}

.model-perf-head {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 14px;
    font-weight: 700;
    color: var(--text);
    margin-bottom: 16px;
}

.model-perf-grid {
    display: grid;
    grid-template-columns: repeat(5, 1fr);
    gap: 20px;
}

.model-perf-item {
    position: relative;
}

.model-perf-item + .model-perf-item::before {
    content: "";
    position: absolute;
    left: -10px;
    top: 50%;
    transform: translateY(-50%);
    width: 1px;
    height: 36px;
    background: var(--border);
}

.model-perf-label {
    font-size: 11px;
    color: var(--text-muted);
    font-weight: 500;
    margin-bottom: 4px;
}

.model-perf-value {
    font-size: 18px;
    font-weight: 800;
    color: var(--text);
    letter-spacing: -0.3px;
}

.model-perf-value.small { font-size: 14px; }

.model-perf-sub {
    font-size: 10px;
    color: #8bbfaa;
    margin-top: 3px;
    display: flex;
    align-items: center;
    gap: 4px;
}

.model-perf-dot {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--teal);
    display: inline-block;
}

.model-perf-dot.gray { background: #94a3b8; }

/* ═══════════════════════════════════════════════════════════
   8. SECTION CARDS & CHART CONTAINER
   ═══════════════════════════════════════════════════════════ */
.section-card {
    background: white;
    border-radius: 12px;
    padding: 20px;
    border: 1px solid var(--border);
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04);
    margin-bottom: 14px;
}

.section-title {
    font-size: 14px;
    font-weight: 700;
    color: var(--text);
    margin-bottom: 14px;
    padding-bottom: 10px;
    border-bottom: 2px solid var(--teal-light);
    display: flex;
    align-items: center;
    justify-content: space-between;
}

.section-title-link {
    font-size: 11px;
    color: var(--teal);
    font-weight: 600;
    cursor: pointer;
    text-decoration: none;
}

.section-title-link:hover {
    text-decoration: underline;
}

.chart-container {
    background: white;
    border-radius: 12px 12px 0 0;
    padding: 14px 18px 10px;
    border: 1px solid var(--border);
    border-bottom: 2px solid var(--teal-light);
    margin-bottom: 0;
}

.chart-title {
    font-size: 14px;
    font-weight: 700;
    color: var(--text);
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin: 0;
}

/* ═══════════════════════════════════════════════════════════
   9. HEADER BAR (trang con)
   ═══════════════════════════════════════════════════════════ */
.header-bar {
    background: linear-gradient(135deg, var(--teal3), var(--teal));
    border-radius: 12px;
    padding: 16px 20px;
    margin-bottom: 20px;
    color: white;
}

.header-bar h2 {
    font-size: 18px;
    font-weight: 700;
    color: white;
    margin: 0 0 4px;
}

.header-bar p {
    font-size: 12px;
    color: rgba(255, 255, 255, 0.85);
    margin: 0;
}

/* ═══════════════════════════════════════════════════════════
   10. ML PIPELINE STEPPER
   ═══════════════════════════════════════════════════════════ */
.pipeline-box {
    background: white;
    border-radius: 12px;
    padding: 16px 20px;
    border: 1px solid var(--border);
    box-shadow: 0 2px 8px rgba(0, 0, 0, 0.04);
    margin-top: 14px;
    display: flex;
    align-items: center;
    gap: 20px;
}

.pipeline-header {
    flex-shrink: 0;
    display: flex;
    align-items: center;
    gap: 10px;
    padding-right: 20px;
    border-right: 1px solid var(--border);
}

.pipeline-header-dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--teal);
    box-shadow: 0 0 0 4px rgba(11, 191, 138, 0.15);
}

.pipeline-header-dot.gray {
    background: #94a3b8;
    box-shadow: none;
}

.pipeline-header-title {
    font-size: 13px;
    font-weight: 700;
    color: var(--text);
}

.pipeline-header-sub {
    display: inline-block;
    background: var(--teal-light);
    color: var(--teal3);
    font-size: 10px;
    font-weight: 700;
    padding: 2px 9px;
    border-radius: 999px;
    margin-top: 3px;
}

.pipeline-header-sub.gray {
    background: #f1f5f9;
    color: #64748b;
}

.pipeline-steps {
    flex: 1;
    display: flex;
    align-items: center;
    justify-content: space-between;
}

.pipeline-step {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 6px;
    flex: 1;
    position: relative;
}

.pipeline-step:not(:last-child)::after {
    content: "";
    position: absolute;
    top: 18px;
    left: calc(50% + 22px);
    right: calc(-50% + 22px);
    height: 2px;
    background: var(--teal);
    z-index: 0;
}

.pipeline-step.pending:not(:last-child)::after {
    background: #e5e7eb;
}

.pipeline-step-icon {
    width: 36px;
    height: 36px;
    border-radius: 50%;
    background: var(--teal-light);
    border: 2px solid var(--teal);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 16px;
    z-index: 1;
    position: relative;
}

.pipeline-step.pending .pipeline-step-icon {
    background: #f8fafc;
    border-color: #cbd5e1;
    opacity: 0.7;
}

.pipeline-step-label {
    font-size: 11px;
    font-weight: 700;
    color: var(--text);
    text-align: center;
    white-space: nowrap;
}

.pipeline-step-status {
    font-size: 10px;
    color: var(--teal3);
    font-weight: 600;
}

.pipeline-step.pending .pipeline-step-status {
    color: #94a3b8;
}

.pipeline-action {
    flex-shrink: 0;
    font-size: 11px;
    color: var(--teal3);
    font-weight: 700;
    background: var(--teal-light);
    padding: 8px 14px;
    border-radius: 8px;
    cursor: pointer;
    border: 1px solid var(--teal-mid);
}

.pipeline-action:hover {
    background: var(--teal-mid);
}

/* ═══════════════════════════════════════════════════════════
   11. EMPTY STATE
   ═══════════════════════════════════════════════════════════ */
.empty-state {
    text-align: center;
    padding: 40px 20px;
    color: var(--text-muted);
}

.empty-state-icon {
    font-size: 42px;
    margin-bottom: 12px;
    opacity: 0.4;
}

.empty-state-title {
    font-size: 14px;
    font-weight: 700;
    color: var(--text);
    margin-bottom: 4px;
}

.empty-state-msg {
    font-size: 12px;
    color: var(--text-muted);
    line-height: 1.5;
}

/* ═══════════════════════════════════════════════════════════
   12. BADGES (semantic)
   ═══════════════════════════════════════════════════════════ */
.badge-high     { background: rgba(239, 68, 68, 0.12);  color: var(--danger); padding: 3px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; }
.badge-medium   { background: rgba(245, 158, 11, 0.12); color: var(--accent); padding: 3px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; }
.badge-low      { background: var(--teal-light);        color: var(--teal3);  padding: 3px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; }
.badge-pending  { background: #fef3c7;                  color: #92400e;       padding: 3px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; }
.badge-active   { background: var(--teal-light);        color: var(--teal3);  padding: 3px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; }
.badge-inactive { background: #f1f5f9;                  color: #64748b;       padding: 3px 10px; border-radius: 6px; font-size: 11px; font-weight: 700; }

.action-call     { background: rgba(239, 68, 68, 0.1);  color: var(--danger); padding: 3px 9px; border-radius: 6px; font-size: 11px; font-weight: 600; }
.action-priority { background: rgba(245, 158, 11, 0.1); color: var(--accent); padding: 3px 9px; border-radius: 6px; font-size: 11px; font-weight: 600; }
.action-monitor  { background: var(--teal-light);       color: var(--teal3);  padding: 3px 9px; border-radius: 6px; font-size: 11px; font-weight: 600; }
.action-routine  { background: #f1f5f9;                 color: #64748b;       padding: 3px 9px; border-radius: 6px; font-size: 11px; font-weight: 600; }

/* ═══════════════════════════════════════════════════════════
   13. COMPANY CARD
   ═══════════════════════════════════════════════════════════ */
.company-card {
    background: white;
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px 16px;
    margin-bottom: 10px;
    cursor: pointer;
    transition: all 0.15s;
    display: flex;
    align-items: center;
    gap: 12px;
}

.company-card:hover {
    border-color: var(--teal);
    background: var(--teal-light);
    transform: translateX(2px);
}

.company-card-avatar {
    width: 44px;
    height: 44px;
    border-radius: 10px;
    background: linear-gradient(135deg, var(--teal3), var(--teal));
    color: white;
    font-weight: 800;
    font-size: 16px;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
}

.company-card-info { flex: 1; }
.company-card-name { font-size: 13px; font-weight: 700; color: var(--text); }
.company-card-meta { font-size: 11px; color: var(--text-muted); margin-top: 2px; }

/* ═══════════════════════════════════════════════════════════
   14. AI INSIGHT PANEL
   ═══════════════════════════════════════════════════════════ */
.ai-panel {
    background: linear-gradient(135deg, var(--dark), var(--dark2));
    border-radius: 12px;
    padding: 18px;
    color: white;
    position: relative;
    overflow: hidden;
    margin-bottom: 14px;
}

.ai-panel::before {
    content: "";
    position: absolute;
    top: -50px; right: -50px;
    width: 180px; height: 180px;
    background: radial-gradient(circle, rgba(11, 191, 138, 0.2) 0%, transparent 70%);
}

.ai-panel-head {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 12px;
    position: relative;
    z-index: 1;
}

.ai-panel-avatar {
    width: 32px;
    height: 32px;
    border-radius: 8px;
    background: var(--teal);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 16px;
}

.ai-panel-title { font-size: 13px; font-weight: 700; color: white; }
.ai-panel-sub   { font-size: 10px; color: rgba(255, 255, 255, 0.55); }

.ai-panel-body {
    font-size: 12px;
    color: rgba(255, 255, 255, 0.85);
    line-height: 1.7;
    position: relative;
    z-index: 1;
}

.ai-panel-item {
    background: rgba(255, 255, 255, 0.06);
    border-left: 3px solid var(--teal);
    padding: 8px 12px;
    margin-bottom: 8px;
    border-radius: 6px;
}

/* ═══════════════════════════════════════════════════════════
   15. ACTIVITY LOG
   ═══════════════════════════════════════════════════════════ */
.activity-item {
    display: flex;
    gap: 10px;
    padding: 10px 0;
    border-bottom: 1px solid var(--border);
}

.activity-item:last-child { border-bottom: none; }

.activity-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--teal);
    flex-shrink: 0;
    margin-top: 6px;
}

.activity-dot.orange { background: var(--accent); }
.activity-dot.red    { background: var(--danger); }

.activity-body { flex: 1; font-size: 12px; }
.activity-user   { font-weight: 700; color: var(--text); }
.activity-action { color: var(--text-muted); }
.activity-time   { font-size: 10px; color: #8bbfaa; margin-top: 2px; }

/* ═══════════════════════════════════════════════════════════
   16. ALERTS
   ═══════════════════════════════════════════════════════════ */
.alert-banner {
    background: #fffbeb;
    border: 1px solid #fde68a;
    border-left: 4px solid var(--accent);
    border-radius: 8px;
    padding: 10px 14px;
    margin-bottom: 14px;
    font-size: 12px;
    color: #92400e;
    display: flex;
    align-items: center;
    gap: 8px;
}

.alert-danger {
    background: #fef2f2;
    border-color: #fecaca;
    border-left-color: var(--danger);
    color: #991b1b;
}

.alert-success {
    background: var(--teal-light);
    border-color: var(--teal-mid);
    border-left-color: var(--teal);
    color: var(--teal3);
}

/* ═══════════════════════════════════════════════════════════
   17. BUTTONS (main content area — KHÔNG ảnh hưởng sidebar)
   Dùng selector chính xác để tránh leak vào sidebar
   ═══════════════════════════════════════════════════════════ */
[data-testid="stAppViewContainer"] section.main .stButton > button,
section.main .stButton > button {
    background: linear-gradient(135deg, var(--teal3), var(--teal)) !important;
    color: white !important;
    border: none !important;
    border-radius: 8px !important;
    font-size: 13px !important;
    font-weight: 600 !important;
    padding: 8px 18px !important;
    box-shadow: 0 4px 12px rgba(11, 191, 138, 0.2) !important;
    transition: all 0.2s !important;
}

[data-testid="stAppViewContainer"] section.main .stButton > button:hover,
section.main .stButton > button:hover {
    transform: translateY(-1px) !important;
    box-shadow: 0 6px 18px rgba(11, 191, 138, 0.35) !important;
}

/* ═══════════════════════════════════════════════════════════
   18. INPUTS & FORMS
   ═══════════════════════════════════════════════════════════ */
.stTextInput input,
[data-testid="stSelectbox"] > div > div {
    border-radius: 8px !important;
    font-size: 13px !important;
    border-color: var(--border) !important;
}

.stTextInput input:focus {
    border-color: var(--teal) !important;
    box-shadow: 0 0 0 3px rgba(11, 191, 138, 0.1) !important;
}

[data-testid="stDataFrame"] {
    border-radius: 10px !important;
    border: 1px solid var(--border) !important;
    overflow: hidden !important;
}

/* ═══════════════════════════════════════════════════════════
   19. TABS
   ═══════════════════════════════════════════════════════════ */
.stTabs [data-baseweb="tab"] {
    font-size: 13px;
    font-weight: 500;
}

.stTabs [aria-selected="true"] {
    color: var(--teal) !important;
    font-weight: 700 !important;
}

.stTabs [data-baseweb="tab-highlight"] {
    background: var(--teal) !important;
}

/* ═══════════════════════════════════════════════════════════
   20. RESPONSIVE
   ═══════════════════════════════════════════════════════════ */
@media (max-width: 1200px) {
    .kpi-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }
    .model-perf-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }
    .pipeline-box {
        flex-direction: column;
        align-items: stretch;
    }
    .pipeline-header {
        border-right: none;
        border-bottom: 1px solid var(--border);
        padding-right: 0;
        padding-bottom: 14px;
    }
}
/* FORCE SIDEBAR TOP SPACING */
section[data-testid="stSidebar"] {
    padding-top: 0 !important;
}

section[data-testid="stSidebar"] > div {
    padding-top: 0 !important;
    margin-top: 0 !important;
}

section[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
    padding-top: 0 !important;
    margin-top: 0 !important;
}

section[data-testid="stSidebar"] .element-container:first-child {
    margin-top: 0 !important;
    padding-top: 0 !important;
}

.sb-brand {
    padding-top: 4px !important;
    margin-top: 0 !important;
}
/* FIX CĂN TRÁI SIDEBAR */

/* Container sidebar */
[data-testid="stSidebar"] [data-testid="stVerticalBlock"] {
    align-items: flex-start !important;
}

/* Button */
[data-testid="stSidebar"] .stButton > button {
    justify-content: flex-start !important;
    text-align: left !important;
}

/* Text bên trong button */
[data-testid="stSidebar"] button p,
[data-testid="stSidebar"] button span,
[data-testid="stSidebar"] button div {
    text-align: left !important;
    justify-content: flex-start !important;
}

/* Section title (HỆ THỐNG, AI...) */
.sidebar-group,
.sb-section-title {
    text-align: left !important;
    padding-left: 8px !important;
}
</style>
"""