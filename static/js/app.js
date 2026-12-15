/**
 * 全场景智能产品文案创作工作流 - 前端交互逻辑
 */

// Attach the per-process local token to same-origin API requests.  The token
// is injected into index.html by the loopback server; other websites cannot
// read it, which prevents them from driving the local API.
(() => {
    const token = document.querySelector('meta[name="cw-local-token"]')?.content || '';
    const nativeFetch = window.fetch.bind(window);
    window.fetch = (input, init = {}) => {
        const url = typeof input === 'string' ? input : input.url;
        const parsed = new URL(url, window.location.href);
        if (parsed.origin === window.location.origin && parsed.pathname.startsWith('/api/')) {
            const headers = new Headers(init.headers || (typeof input !== 'string' ? input.headers : undefined));
            if (token) headers.set('X-CW-Token', token);
            init = { ...init, headers };
        }
        return nativeFetch(input, init);
    };
})();

// ==================== 全局状态 ====================
const STATE = {
    currentModule: 1,
    imageAnalysis: null,
    productBrief: null,
    referenceAnalysis: null,
    viralFormula: '',
    apiConfigured: false,
    // 全局数据总线 - 各模块的输出可被其他模块引用
    exports: {
        integration: null,   // Module 1 整合结果
        copy_m1: null,       // Module 1 生成的文案
        copy_m2: null,       // Module 2 改写的文案
        copy_m3: null,       // Module 3 优化的文案
        batch_results: null, // 批量生成结果
        platform_m1: null,   // Module 1 选择的平台
    }
};

// ==================== 全局数据总线 ====================

/**
 * 将数据发布到全局总线
 */
function publishExport(key, value) {
    STATE.exports[key] = value;
    // 更新所有"引入"按钮的可用状态
    updateImportButtons();
}

/**
 * 从全局总线获取数据
 */
function consumeExport(key) {
    return STATE.exports[key];
}

/**
 * 检查是否有可引入的数据
 */
function hasExports() {
    return !!(STATE.exports.integration || STATE.exports.copy_m1 ||
              STATE.exports.copy_m2 || STATE.exports.copy_m3);
}

/**
 * 更新所有"引入"按钮的显示状态
 */
function updateImportButtons() {
    document.querySelectorAll('.import-btn').forEach(btn => {
        const source = btn.dataset.source;
        const hasData = !!STATE.exports[source];
        if (hasData) {
            btn.classList.add('has-data');
            btn.title = '点击引入数据';
        } else {
            btn.classList.remove('has-data');
            btn.title = '暂无可用数据';
        }
    });
}

/**
 * 引入数据到目标模块
 */
function importData(targetField, sourceKey) {
    const data = STATE.exports[sourceKey];
    if (!data) {
        showToast('暂无可引入的数据', 'error');
        return;
    }

    // 根据目标字段类型填充
    if (targetField === 'adaptCopyInput') {
        document.getElementById('adaptCopyInput').value = typeof data === 'string' ? data : JSON.stringify(data, null, 2);
    } else if (targetField === 'originalCopy') {
        document.getElementById('originalCopy').value = typeof data === 'string' ? data : '';
    } else if (targetField === 'referenceText') {
        document.getElementById('referenceText').value = typeof data === 'string' ? data : '';
    } else if (targetField === 'dim2_selling' && STATE.exports.integration) {
        const integration = STATE.exports.integration;
        document.getElementById('dim2_selling').value = integration.product_profile?.core_advantage || '';
    } else if (targetField === 'dim2_pain' && STATE.exports.integration) {
        const integration = STATE.exports.integration;
        const msgs = integration.key_messages || [];
        document.getElementById('dim2_pain').value = msgs.slice(0, 2).join('；');
    } else if (targetField === 'dim3_selling' && STATE.exports.integration) {
        const integration = STATE.exports.integration;
        document.getElementById('dim3_selling').value = integration.product_profile?.core_advantage || '';
    }

    showToast('数据已引入！');
}

// ==================== 初始化 ====================
let _apiCheckTimer = null;
let _apiChecking = false;

document.addEventListener('DOMContentLoaded', () => {
    checkApiStatus();
    setupPlatformFeatureCards();
    initPlatformSelects();
    // 每 60 秒自动复查 API 状态
    _apiCheckTimer = setInterval(checkApiStatus, 60000);
    // 窗口重新获得焦点时复查
    window.addEventListener('focus', checkApiStatus);
});

function _setApiStatus(state, text) {
    const dot = document.getElementById('apiStatus');
    const txt = document.getElementById('apiStatusText');
    if (!dot || !txt) return;
    dot.className = 'status-dot ' + state;
    txt.textContent = text;
    txt.title = text;
}

function checkApiStatus() {
    if (_apiChecking) return;
    _apiChecking = true;

    // 第一步：快速检查配置是否存在
    fetch('/api/config')
        .then(r => r.json())
        .then(config => {
            STATE.apiConfigured = config.api_configured;
            STATE.apiModel = config.model || '';

            if (!config.api_configured) {
                _setApiStatus('offline', '未配置 API Key');
                _apiChecking = false;
                return;
            }

            // 有 Key → 显示检查中，然后实际测试连通性
            _setApiStatus('checking', `检查连接中 (${config.model})...`);

            fetch('/api/llm-test')
                .then(r => r.json())
                .then(data => {
                    if (data.success) {
                        _setApiStatus('online', `AI已就绪 (${config.model})`);
                    } else {
                        const raw = (data.error || '连接失败').replace(/\n/g, ' ');
                        // 状态栏只显示简短原因，完整错误放 tooltip
                        let short = '连接失败';
                        if (/401|403|Invalid API Key|api.?key/i.test(raw)) short = 'API Key 无效';
                        else if (/404|Not Found/i.test(raw)) short = 'API 地址错误 (404)';
                        else if (/429|rate.?limit/i.test(raw)) short = '请求频率超限';
                        else if (/timeout|ETIMEDOUT|ECONNREFUSED/i.test(raw)) short = '网络连接超时';
                        else if (/5\d\d/.test(raw)) short = '服务端错误';
                        const m = raw.match(/HTTP\s+(\d{3})/);
                        if (m) short += ` (${m[1]})`;
                        _setApiStatus('error', short);
                        document.getElementById('apiStatusText').title = raw;
                    }
                })
                .catch(() => {
                    _setApiStatus('error', 'API测试请求失败');
                })
                .finally(() => { _apiChecking = false; });
        })
        .catch(() => {
            _setApiStatus('offline', '服务未连接');
            _apiChecking = false;
        });
}

function initPlatformSelects() {
    // 同步所有平台选择器
    const selects = document.querySelectorAll('.platform-select');
    selects.forEach(select => {
        select.addEventListener('change', () => {
            // Module 4: 更新平台特征卡片
            if (select.id === 'sourcePlatform' || select.id === 'targetPlatform') {
                updatePlatformFeatures();
            }
        });
    });
}

// ==================== 模块切换 ====================
function switchModule(moduleNum) {
    STATE.currentModule = moduleNum;

    // 更新导航按钮
    document.querySelectorAll('.module-btn').forEach(btn => btn.classList.remove('active'));
    document.querySelector(`.module-btn[data-module="${moduleNum}"]`).classList.add('active');

    // 更新面板
    document.querySelectorAll('.module-panel').forEach(panel => panel.classList.remove('active'));
    document.getElementById(`module${moduleNum}`).classList.add('active');

    // Module 4 特殊处理
    if (moduleNum === 4) {
        updatePlatformFeatures();
    }
}

// ==================== 通用工具 ====================
function showLoading(text = '处理中...') {
    document.getElementById('loadingText').textContent = text;
    document.getElementById('loadingOverlay').style.display = 'flex';
}

function hideLoading() {
    document.getElementById('loadingOverlay').style.display = 'none';
}

function showToast(message, type = 'success') {
    const toast = document.getElementById('toast');
    toast.textContent = message;
    toast.className = `toast ${type}`;
    toast.style.display = 'block';
    setTimeout(() => { toast.style.display = 'none'; }, 3000);
}

function copyToClipboard(elementId) {
    const el = document.getElementById(elementId);
    const text = el.textContent || el.innerText;
    navigator.clipboard.writeText(text).then(() => {
        showToast('已复制到剪贴板');
    }).catch(() => {
        showToast('复制失败，请手动选择', 'error');
    });
}

// ==================== Module 1: 图文智能整合 ====================

function handleImageUpload(input) {
    if (!input.files || !input.files[0]) return;
    const file = input.files[0];

    // 1) 先做本地预览（不立即识别）
    const reader = new FileReader();
    reader.onload = function(e) {
        document.getElementById('previewImg').src = e.target.result;
        document.getElementById('imagePreview').style.display = 'block';
        document.querySelector('.upload-placeholder').style.display = 'none';
    };
    reader.readAsDataURL(file);

    // 2) 先浏览用户已填写的 7 维产品信息，作为视觉识别的校正线索，避免认错产品
    const dim = collectDimensionHints();
    if (dim.hasContent) {
        analyzeImage(file, dim.text);
        return;
    }

    // 3) 用户未填写任何信息：询问是否联网搜索辅助识别
    const wantSearch = confirm(
        '尚未填写产品信息。为减少产品识别错误，是否先联网搜索产品资料？\n\n' +
        '【确定】联网搜索（需输入产品关键词）\n【取消】不搜索，直接进行图片识别'
    );
    if (!wantSearch) {
        analyzeImage(file, '');
        return;
    }
    const keyword = prompt('请输入产品名称或关键词用于联网检索（点取消则直接识别）：');
    if (keyword === null) { analyzeImage(file, ''); return; }
    const kw = keyword.trim();
    if (kw.length < 2) {
        showToast('关键词过短，直接进行图片识别');
        analyzeImage(file, '');
        return;
    }
    searchProductThenAnalyze(file, kw);
}

// 收集 7 维产品输入，返回是否有内容及拼接文本
function collectDimensionHints() {
    const dims = {
        "引流钩子": "dim_hook", "核心卖点": "dim_selling", "用户痛点": "dim_pain",
        "目标人群": "dim_target", "使用场景": "dim_scene",
        "使用体验": "dim_experience", "品牌背书": "dim_brand"
    };
    const lines = [];
    Object.keys(dims).forEach(k => {
        const el = document.getElementById(dims[k]);
        const v = el ? el.value.trim() : '';
        if (v) lines.push("- " + k + ": " + v);
    });
    return { hasContent: lines.length > 0, text: lines.join("\n") };
}

// 联网检索产品资料后再识别
async function searchProductThenAnalyze(file, keyword) {
    showLoading('正在联网检索产品资料...');
    let hint = "用户提供的产品关键词：" + keyword;
    try {
        const r = await fetch('/api/product-search', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ keyword })
        });
        const d = await r.json();
        hideLoading();
        if (d.success && d.results && d.results.length) {
            const top = d.results.slice(0, 5)
                .map((x, idx) => (idx + 1) + ". " + x.title + "：" + x.snippet).join("\n");
            hint += "\n联网检索到的参考资料（仅供校正，若与图片冲突以图片为准）：\n" + top;
            showToast("已检索到 " + d.results.length + " 条资料，开始识别图片");
        } else {
            showToast(d.note || '未检索到资料，直接识别图片');
        }
    } catch (e) {
        hideLoading();
        showToast('检索失败，直接识别图片：' + e.message, 'error');
    }
    analyzeImage(file, hint);
}

// 实际上传并进行视觉分析（hint 为可选的产品校正线索）
function analyzeImage(file, hint) {
    const formData = new FormData();
    formData.append('file', file);
    if (hint && hint.trim()) formData.append('user_hint', hint);

    showLoading(hint && hint.trim() ? '正在结合产品信息分析图片...' : '正在分析产品图片...');

    fetch('/api/analyze-image', {
        method: 'POST',
        body: formData
    })
    .then(r => r.json())
    .then(data => {
        hideLoading();
        if (data.success) {
            STATE.imageAnalysis = data.analysis;
            document.getElementById('imageAnalysis').style.display = 'block';
            document.getElementById('visualDesc').textContent = data.analysis.visual_description || '分析完成';
            showToast('图片分析完成');
            updateStepIndicator(2);
        } else {
            showToast(data.error || '分析失败', 'error');
        }
    })
    .catch(err => {
        hideLoading();
        showToast('分析失败: ' + err.message, 'error');
    });
}

function removeImage() {
    document.getElementById('imageInput').value = '';
    document.getElementById('imagePreview').style.display = 'none';
    document.querySelector('.upload-placeholder').style.display = 'block';
    document.getElementById('imageAnalysis').style.display = 'none';
    STATE.imageAnalysis = null;
    updateStepIndicator(1);
}

function integrateInfo() {
    // 检查图片分析是否为 mock 数据
    const isMockAnalysis = STATE.imageAnalysis?.model_used === 'mock';
    const visualInfo = isMockAnalysis ? '' : (STATE.imageAnalysis?.visual_description || '');

    const dimensions = {
        "引流钩子": document.getElementById('dim_hook').value,
        "核心卖点": document.getElementById('dim_selling').value,
        "用户痛点": document.getElementById('dim_pain').value,
        "目标人群": document.getElementById('dim_target').value,
        "使用场景": document.getElementById('dim_scene').value,
        "使用体验": document.getElementById('dim_experience').value,
        "品牌背书": document.getElementById('dim_brand').value
    };

    // 检查是否有内容
    const hasContent = Object.values(dimensions).some(v => v.trim());
    if (!hasContent && !visualInfo) {
        showToast('请至少上传图片或填写产品信息', 'error');
        return;
    }

    showLoading('正在智能整合信息...');

    fetch('/api/integrate-info', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
                    module_id: "m1",
                    visual_info: visualInfo,
            dimensions: dimensions
        })
    })
    .then(r => r.json())
    .then(data => {
        hideLoading();
        if (data.success) {
            STATE.productBrief = data.integration;
            publishExport('integration', data.integration);  // 发布到全局总线
            publishExport('platform_m1', document.getElementById('platformSelect1').value);
            document.getElementById('outputPlaceholder1').style.display = 'none';
            document.getElementById('outputResult1').style.display = 'block';
            document.getElementById('integrationCard').style.display = 'block';
            document.getElementById('integrationContent').innerHTML = formatIntegration(data.integration);
            updateStepIndicator(3);
            showToast('信息整合完成，可以生成文案了');
        } else {
            showToast(data.error || '整合失败', 'error');
        }
    })
    .catch(err => {
        hideLoading();
        showToast('整合失败: ' + err.message, 'error');
    });
}

function formatIntegration(integration) {
    if (!integration) return '';
    let html = '';

    if (integration.product_profile) {
        const p = integration.product_profile;
        html += `<p><strong>📍 一句话定位：</strong>${p.one_liner || ''}</p>`;
        html += `<p><strong>💎 核心优势：</strong>${p.core_advantage || ''}</p>`;
    }

    if (integration.copy_angles && integration.copy_angles.length > 0) {
        html += '<p style="margin-top:10px"><strong>🎯 文案切入点：</strong></p>';
        integration.copy_angles.forEach((a, i) => {
            html += `<p style="margin-left:12px;font-size:13px">${i+1}. <strong>${a.angle_name || ''}</strong> — ${a.hook_line || ''}</p>`;
        });
    }

    if (integration.key_messages) {
        html += '<p style="margin-top:10px"><strong>📌 关键信息：</strong></p>';
        integration.key_messages.forEach(m => {
            html += `<p style="margin-left:12px;font-size:13px">• ${m}</p>`;
        });
    }

    if (integration.tone_guide) {
        html += `<p style="margin-top:10px"><strong>🎭 情感基调：</strong>${integration.tone_guide}</p>`;
    }

    return html;
}

function generateCopy(module) {
    if (!STATE.productBrief) {
        showToast('请先完成"智能信息整合"', 'error');
        return;
    }

    const platform = document.getElementById('platformSelect1').value;
    showLoading(`正在生成${platform}文案...`);

    fetch('/api/generate-copy', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
                    module_id: "m1",
                    product_brief: STATE.productBrief,
            platform: platform,
            copy_type: '种草文案'
        })
    })
    .then(r => r.json())
    .then(data => {
        hideLoading();
        if (data.success) {
            document.getElementById('copyCard1').style.display = 'block';
            document.getElementById('copyText1').textContent = data.copy_text;
            publishExport('copy_m1', data.copy_text);  // 发布到全局总线
            publishExport('platform_m1', platform);
            updateStepIndicator(4);
            showToast('文案生成成功！');
        } else {
            showToast(data.error || '生成失败', 'error');
        }
    })
    .catch(err => {
        hideLoading();
        showToast('生成失败: ' + err.message, 'error');
    });
}

function updateStepIndicator(step) {
    const steps = document.querySelectorAll('#module1 .step');
    steps.forEach((s, i) => {
        if (i < step) s.classList.add('active');
        else s.classList.remove('active');
    });
}

function adaptToOtherPlatforms() {
    switchModule(4);
    const copyText = document.getElementById('copyText1').textContent;
    document.getElementById('adaptCopyInput').value = copyText;
    document.getElementById('sourcePlatform').value = document.getElementById('platformSelect1').value;
}

function toggleBatchPanel() {
    const panel = document.getElementById('batchPanelM1');
    if (!STATE.productBrief) {
        showToast('请先完成"智能信息整合"', 'error');
        return;
    }
    panel.style.display = panel.style.display === 'none' ? 'block' : 'none';
}

function generateStoryboardFromCopy(copyElementId) {
    const copyText = document.getElementById(copyElementId).textContent;
    switchModule(3);
    document.getElementById('originalCopy').value = copyText;
    document.getElementById('platformSelect3').value = document.getElementById('platformSelect1')?.value || '抖音';
}

// ==================== Module 2: 对标文案改写 ====================

function analyzeReference() {
    const text = document.getElementById('referenceText').value.trim();
    if (!text) {
        showToast('请粘贴对标文案', 'error');
        return;
    }

    showLoading('正在深度拆解对标文案...');

    fetch('/api/analyze-reference', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
                    module_id: "m2",
                    reference_text: text })
    })
    .then(r => r.json())
    .then(data => {
        hideLoading();
        if (data.success) {
            STATE.referenceAnalysis = data.analysis;
            document.getElementById('outputPlaceholder2').style.display = 'none';
            document.getElementById('outputResult2').style.display = 'block';
            document.getElementById('analysisCard').style.display = 'block';
            document.getElementById('analysisContent').innerHTML = formatAnalysis(data.analysis);
            showToast('拆解完成，请填写产品信息并改写');
        } else {
            showToast(data.error || '分析失败', 'error');
        }
    })
    .catch(err => {
        hideLoading();
        showToast('分析失败: ' + err.message, 'error');
    });
}

function formatAnalysis(analysis) {
    if (!analysis) return '';
    let html = '';

    // 新版5层深度拆解格式
    const surface = analysis.surface_structure || {};
    const psychology = analysis.psychology_chain || {};
    const funnel = analysis.conversion_funnel || {};
    const viral = analysis.viral_formula || {};

    // 表层结构
    if (surface.narrative_arc || analysis.narrative_structure) {
        html += `<p style="margin-bottom:8px"><strong>📌 叙事弧线：</strong>${surface.narrative_arc || analysis.narrative_structure || ''}</p>`;
    }
    if (surface.rhythm_pattern || analysis.rhythm_pattern) {
        html += `<p style="margin-bottom:8px"><strong>🎵 话术节奏：</strong>${surface.rhythm_pattern || analysis.rhythm_pattern || ''}</p>`;
    }
    if (surface.punctuation_strategy) {
        html += `<p style="margin-bottom:8px"><strong>✏️ 标点策略：</strong>${surface.punctuation_strategy}</p>`;
    }

    // 心理触发链
    if (psychology.attention_hook || analysis.hook_strategy) {
        html += `<p style="margin-bottom:8px"><strong>🧠 注意力钩子：</strong>${psychology.attention_hook || analysis.hook_strategy || ''}</p>`;
    }
    if (psychology.trust_ladder && psychology.trust_ladder.length > 0) {
        html += '<p style="margin-bottom:4px"><strong>🪜 信任阶梯：</strong></p>';
        psychology.trust_ladder.forEach((step, i) => {
            html += `<p style="margin-left:12px;font-size:13px">${i+1}. ${step}</p>`;
        });
    }
    if (psychology.emotion_curve) {
        html += `<p style="margin-bottom:8px"><strong>📈 情绪曲线：</strong>${psychology.emotion_curve}</p>`;
    }
    if (psychology.social_currency) {
        html += `<p style="margin-bottom:8px"><strong>💰 社交货币：</strong>${psychology.social_currency}</p>`;
    }

    // 转化漏斗
    if (funnel.stop_design || analysis.trust_building) {
        html += `<p style="margin-bottom:8px"><strong>🛑 停留设计：</strong>${funnel.stop_design || analysis.trust_building || ''}</p>`;
    }
    if (funnel.read_push) {
        html += `<p style="margin-bottom:8px"><strong>👀 阅读推进：</strong>${funnel.read_push}</p>`;
    }
    if (funnel.decision_push || analysis.conversion_design) {
        html += `<p style="margin-bottom:8px"><strong>⚡ 决策推动：</strong>${funnel.decision_push || analysis.conversion_design || ''}</p>`;
    }
    if (funnel.action_trigger) {
        html += `<p style="margin-bottom:8px"><strong>🎯 行动触发：</strong>${funnel.action_trigger}</p>`;
    }

    // 爆款公式
    const viralFormula = viral.template || analysis.viral_formula;
    if (viralFormula) {
        STATE.viralFormula = viralFormula;
        html += `<div style="margin-top:10px;padding:10px;background:#fef3c7;border-radius:6px"><strong>💥 爆款公式：</strong><br>${viralFormula}</div>`;
    }
    if (viral.must_have && viral.must_have.length > 0) {
        html += '<p style="margin-top:6px"><strong>✅ 必要条件：</strong></p>';
        viral.must_have.forEach(e => { html += `<p style="margin-left:12px;font-size:13px">• ${e}</p>`; });
    }
    if (viral.best_for) {
        html += `<p style="margin-bottom:8px"><strong>🎯 最适合：</strong>${viral.best_for}</p>`;
    }

    // 风险预警
    if (analysis.risk_warning && analysis.risk_warning.length > 0) {
        html += '<p style="margin-top:6px"><strong>⚠️ 风险预警：</strong></p>';
        analysis.risk_warning.forEach(e => { html += `<p style="margin-left:12px;font-size:13px;color:#c0392b">• ${e}</p>`; });
    }

    // 可复刻要素
    if (analysis.replicable_elements && analysis.replicable_elements.length > 0) {
        html += '<p style="margin-top:6px"><strong>🔑 可复刻要素：</strong></p>';
        analysis.replicable_elements.forEach(e => {
            html += `<p style="margin-left:12px;font-size:13px">• ${e}</p>`;
        });
    }

    return html;
}

function rewriteCopy() {
    const referenceText = document.getElementById('referenceText').value.trim();
    if (!referenceText || !STATE.referenceAnalysis) {
        showToast('请先完成对标文案拆解', 'error');
        return;
    }

    const productBrief = {
        "核心卖点": document.getElementById('dim2_selling').value,
        "用户痛点": document.getElementById('dim2_pain').value,
        "使用体验": document.getElementById('dim2_experience').value
    };

    if (!Object.values(productBrief).some(v => v.trim())) {
        showToast('请至少填写一项产品信息', 'error');
        return;
    }

    const platform = document.getElementById('platformSelect2').value;
    showLoading(`正在对标改写（${platform}风格）...`);

    fetch('/api/rewrite-copy', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
                    module_id: "m2",
                    reference_text: referenceText,
            reference_analysis: STATE.referenceAnalysis,
            viral_formula: STATE.viralFormula,
            product_brief: productBrief,
            platform: platform
        })
    })
    .then(r => r.json())
    .then(data => {
        hideLoading();
        if (data.success) {
            document.getElementById('copyCard2').style.display = 'block';
            document.getElementById('copyText2').textContent = data.copy_text;
            publishExport('copy_m2', data.copy_text);  // 发布到全局总线
            showToast('对标改写成功！');
        } else {
            showToast(data.error || '改写失败', 'error');
        }
    })
    .catch(err => {
        hideLoading();
        showToast('改写失败: ' + err.message, 'error');
    });
}

// ==================== Module 3: 文案优化 + 分镜 ====================

function optimizeCopy() {
    const original = document.getElementById('originalCopy').value.trim();
    if (!original) {
        showToast('请粘贴需要优化的文案', 'error');
        return;
    }

    const productInfo = {
        "核心卖点": document.getElementById('dim3_selling').value,
        "使用场景": document.getElementById('dim3_scene').value
    };

    showLoading('正在智能优化文案...');

    fetch('/api/optimize-copy', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
                    module_id: "m3",
                    original_copy: original,
            product_info: productInfo
        })
    })
    .then(r => r.json())
    .then(data => {
        hideLoading();
        if (data.success) {
            document.getElementById('outputPlaceholder3').style.display = 'none';
            document.getElementById('copyCard3').style.display = 'block';
            document.getElementById('copyText3').textContent = data.result.optimized || data.result;
            publishExport('copy_m3', data.result.optimized || data.result);  // 发布到全局总线
            switchResultTab('optimized');
            showToast('文案优化完成！');
        } else {
            showToast(data.error || '优化失败', 'error');
        }
    })
    .catch(err => {
        hideLoading();
        showToast('优化失败: ' + err.message, 'error');
    });
}

function generateStoryboard() {
    const copyText = document.getElementById('originalCopy').value.trim() ||
                     document.getElementById('copyText3').textContent.trim();
    if (!copyText) {
        showToast('请先粘贴文案或完成优化', 'error');
        return;
    }

    const platform = document.getElementById('platformSelect3').value;
    const shotCount = parseInt(document.getElementById('shotCount').value) || 8;

    const productInfo = {
        "核心卖点": document.getElementById('dim3_selling').value,
        "使用场景": document.getElementById('dim3_scene').value
    };

    showLoading(`正在生成分镜脚本（${platform}·${shotCount}镜）...`);

    fetch('/api/generate-storyboard', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
                    module_id: "m3",
                    copy_text: copyText,
            product_info: productInfo,
            platform: platform,
            shot_count: shotCount
        })
    })
    .then(r => r.json())
    .then(data => {
        hideLoading();
        if (data.success) {
            document.getElementById('outputPlaceholder3').style.display = 'none';
            document.getElementById('storyboardCard').style.display = 'block';
            document.getElementById('storyboardText').textContent = data.formatted;
            switchResultTab('storyboard');
            showToast('分镜脚本生成成功！');
        } else {
            showToast(data.error || '生成失败', 'error');
        }
    })
    .catch(err => {
        hideLoading();
        showToast('生成失败: ' + err.message, 'error');
    });
}

function switchResultTab(tab) {
    document.querySelectorAll('#outputPanel3 .tab-btn').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('#outputPanel3 .result-tab').forEach(t => t.classList.remove('active'));

    if (tab === 'optimized') {
        document.querySelector('#outputPanel3 .tab-btn:nth-child(1)').classList.add('active');
        document.getElementById('optimizedResult').classList.add('active');
    } else {
        document.querySelector('#outputPanel3 .tab-btn:nth-child(2)').classList.add('active');
        document.getElementById('storyboardResult').classList.add('active');
    }
}

// ==================== Module 4: 多平台适配 ====================

function setupPlatformFeatureCards() {
    // 初始填充
    updatePlatformFeatures();
}

function updatePlatformFeatures() {
    const source = document.getElementById('sourcePlatform')?.value || '小红书';
    const target = document.getElementById('targetPlatform')?.value || '抖音';

    fetch('/api/config')
        .then(r => r.json())
        .then(config => {
            const srcFeature = config.platforms?.[source];
            const tgtFeature = config.platforms?.[target];

            if (srcFeature) {
                const card = document.getElementById('sourceFeature');
                if (card) {
                    card.querySelector('.feature-platform').textContent = `📤 ${source}`;
                    card.querySelector('.feature-info').innerHTML = `
                        <strong>节奏：</strong>${srcFeature.tone}<br>
                        <strong>风格：</strong>${srcFeature.style}<br>
                        <strong>结构：</strong>${srcFeature.structure}
                    `;
                }
            }

            if (tgtFeature) {
                const card = document.getElementById('targetFeature');
                if (card) {
                    card.querySelector('.feature-platform').textContent = `📥 ${target}`;
                    card.querySelector('.feature-info').innerHTML = `
                        <strong>节奏：</strong>${tgtFeature.tone}<br>
                        <strong>风格：</strong>${tgtFeature.style}<br>
                        <strong>结构：</strong>${tgtFeature.structure}
                    `;
                }
            }
        });
}

function adaptPlatform() {
    const copyText = document.getElementById('adaptCopyInput').value.trim();
    if (!copyText) {
        showToast('请粘贴需要适配的文案', 'error');
        return;
    }

    const sourcePlatform = document.getElementById('sourcePlatform').value;
    const targetPlatform = document.getElementById('targetPlatform').value;

    if (sourcePlatform === targetPlatform) {
        showToast('源平台和目标平台相同，无需适配', 'error');
        return;
    }

    showLoading(`正在从${sourcePlatform}适配到${targetPlatform}...`);

    fetch('/api/adapt-platform', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
                    module_id: "m4",
                    copy_text: copyText,
            source_platform: sourcePlatform,
            target_platform: targetPlatform
        })
    })
    .then(r => r.json())
    .then(data => {
        hideLoading();
        if (data.success) {
            document.getElementById('outputPlaceholder4').style.display = 'none';
            document.getElementById('copyCard4').style.display = 'block';
            document.getElementById('copyText4').textContent = data.copy_text;
            document.getElementById('btnCopy4').style.display = 'inline-flex';
            showToast(`已适配为${targetPlatform}风格！`);
        } else {
            showToast(data.error || '适配失败', 'error');
        }
    })
    .catch(err => {
        hideLoading();
        showToast('适配失败: ' + err.message, 'error');
    });
}

function batchGenerate() {
    if (!STATE.productBrief) {
        showToast('请先在Module 1完成信息整合', 'error');
        return;
    }

    const checkboxes = document.querySelectorAll('.batch-platforms input[type="checkbox"]:checked');
    const platforms = Array.from(checkboxes).map(c => c.value);

    if (platforms.length === 0) {
        showToast('请至少选择一个平台', 'error');
        return;
    }

    showLoading(`正在批量生成（${platforms.join('、')}）...`);

    fetch('/api/batch-generate-v2', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
                    module_id: "m4",
                    product_brief: STATE.productBrief,
            platforms: platforms,
            copy_type: '种草文案'
        })
    })
    .then(r => r.json())
    .then(data => {
        hideLoading();
        if (data.success) {
            publishExport('batch_results', data.results);  // 发布到全局总线
            const container = document.getElementById('batchResults');
            container.innerHTML = '';
            container.style.display = 'grid';

            const resultMap = {
                '小红书': '🍠', '抖音': '🎵', '视频号': '📱', '快手': '⚡'
            };

            Object.entries(data.results).forEach(([platform, copy]) => {
                const div = document.createElement('div');
                div.className = 'batch-item';
                div.innerHTML = `
                    <h5>${resultMap[platform] || ''} ${platform}</h5>
                    <div class="copy-text">${copy}</div>
                    <div class="batch-item-actions">
                        <button class="btn-sm" onclick="copyBatchItem(this)">📋 复制</button>
                        <button class="btn-sm" onclick="sendToModule3('${platform.replace(/'/g, "\\'")}')">✏️ 优化</button>
                        <button class="btn-sm" onclick="sendToModule4('${platform.replace(/'/g, "\\'")}')">🔄 适配</button>
                    </div>
                `;
                container.appendChild(div);
            });

            showToast('批量生成完成！');
        } else {
            showToast(data.error || '批量生成失败', 'error');
        }
    })
    .catch(err => {
        hideLoading();
        showToast('批量生成失败: ' + err.message, 'error');
    });
}

function copyBatchItem(btn) {
    const text = btn.closest('.batch-item').querySelector('.copy-text').textContent;
    navigator.clipboard.writeText(text).then(() => showToast('已复制到剪贴板'));
}

function sendToModule3(platform) {
    const results = STATE.exports.batch_results;
    if (!results || !results[platform]) return;
    document.getElementById('originalCopy').value = results[platform];
    switchModule(3);
    showToast('已发送到模块3，可直接优化或生成分镜');
}

function sendToModule4(platform) {
    const results = STATE.exports.batch_results;
    if (!results || !results[platform]) return;
    document.getElementById('adaptCopyInput').value = results[platform];
    document.getElementById('sourcePlatform').value = platform;
    switchModule(4);
    showToast('已发送到模块4');
}

// ==================== 键盘快捷键 ====================
document.addEventListener('keydown', (e) => {
    // Ctrl+1~4 切换模块
    if (e.ctrlKey && e.key >= '1' && e.key <= '4') {
        e.preventDefault();
        switchModule(parseInt(e.key));
    }
    // Ctrl+Enter 提交当前模块
    if (e.ctrlKey && e.key === 'Enter') {
        e.preventDefault();
        switch (STATE.currentModule) {
            case 1: generateCopy(1); break;
            case 2: rewriteCopy(); break;
            case 3: document.getElementById('originalCopy').value.trim() &&
                    document.getElementById('copyText3').textContent.trim()
                    ? generateStoryboard() : optimizeCopy(); break;
            case 4: adaptPlatform(); break;
        }
    }
    // Esc 关闭弹窗
    if (e.key === 'Escape') {
        closeSettings();
        closeLoginGuide();
    }
});

// ==================== Module 1: 批量文案生成 ====================

function batchGenerateM1() {
    if (!STATE.productBrief) {
        showToast('请先完成"智能信息整合"', 'error');
        return;
    }

    const checkboxes = document.querySelectorAll('#batchPlatformsM1 input[type="checkbox"]:checked');
    const platforms = Array.from(checkboxes).map(c => c.value);

    if (platforms.length === 0) {
        showToast('请至少选择一个平台', 'error');
        return;
    }

    showLoading(`正在批量生成（${platforms.join('、')}）...`);

    fetch('/api/batch-generate-v2', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
                    module_id: "m1",
                    product_brief: STATE.productBrief,
            platforms: platforms,
            copy_type: '种草文案'
        })
    })
    .then(r => r.json())
    .then(data => {
        hideLoading();
        if (data.success) {
            publishExport('batch_results', data.results);
            const container = document.getElementById('batchResultsM1');
            container.innerHTML = '';
            container.style.display = 'grid';

            const resultMap = {
                '小红书': '🍠', '抖音': '🎵', '视频号': '📱', '快手': '⚡'
            };

            Object.entries(data.results).forEach(([platform, copy]) => {
                const div = document.createElement('div');
                div.className = 'batch-item';
                div.innerHTML = `
                    <h5>${resultMap[platform] || ''} ${platform}</h5>
                    <div class="copy-text">${copy}</div>
                    <div class="batch-item-actions">
                        <button class="btn-sm" onclick="copyBatchItem(this)">📋 复制</button>
                        <button class="btn-sm" onclick="sendBatchToOptimize('${platform.replace(/'/g, "\\'")}')">✏️ 优化</button>
                        <button class="btn-sm" onclick="sendBatchToStoryboard('${platform.replace(/'/g, "\\'")}')">🎬 分镜</button>
                        <button class="btn-sm" onclick="sendBatchToAdapt('${platform.replace(/'/g, "\\'")}')">🔄 适配</button>
                    </div>
                `;
                container.appendChild(div);
            });

            showToast(`批量生成完成！${platforms.length}个平台文案已生成`);
        } else {
            showToast(data.error || '批量生成失败', 'error');
        }
    })
    .catch(err => {
        hideLoading();
        showToast('批量生成失败: ' + err.message, 'error');
    });
}

function sendBatchToOptimize(platform) {
    const results = STATE.exports.batch_results;
    if (!results || !results[platform]) return;
    document.getElementById('originalCopy').value = results[platform];
    switchModule(3);
    showToast('已发送到模块3');
}

function sendBatchToStoryboard(platform) {
    const results = STATE.exports.batch_results;
    if (!results || !results[platform]) return;
    document.getElementById('originalCopy').value = results[platform];
    switchModule(3);
    showToast('已发送到模块3，点击"生成分镜脚本"');
}

function sendBatchToAdapt(platform) {
    const results = STATE.exports.batch_results;
    if (!results || !results[platform]) return;
    document.getElementById('adaptCopyInput').value = results[platform];
    document.getElementById('sourcePlatform').value = platform;
    switchModule(4);
    showToast('已发送到模块4');
}

// ==================== Module 2: 链接抓取 ====================

function switchSearchTab(tab) {
    document.querySelectorAll('.search-tabs .tab-btn').forEach(b => b.classList.remove('active'));
    document.querySelectorAll('.search-tab-content').forEach(t => t.classList.remove('active'));

    const tabs = { 'video-analyze': 'videoAnalyzeTab', video: 'videoTranscribeTab', import: 'dataImportTab' };
    const buttons = document.querySelectorAll('.search-tabs .tab-btn');
    const order = ['video-analyze', 'video', 'import'];
    const idx = order.indexOf(tab);

    if (tabs[tab] && buttons[idx]) {
        buttons[idx].classList.add('active');
        const el = document.getElementById(tabs[tab]);
        if (el) el.classList.add('active');
    }
}


// ==================== 视频识别理解（v2.3 新增） ====================

function getVideoConfig() {
    return {
        api_key: document.getElementById('videoApiKey')?.value?.trim() || '',
        api_base: document.getElementById('videoApiBase')?.value?.trim() || 'https://api.openai.com/v1',
        model: document.getElementById('videoModel')?.value?.trim() || 'gpt-4o',
    };
}

function showVideoAnalyzeStatus(msg, type = 'info') {
    const el = document.getElementById('videoAnalyzeStatus');
    if (!el) return;
    el.style.display = 'block';
    el.className = 'search-status ' + type;
    el.textContent = msg;
}

function renderVideoAnalysis(analysis) {
    const container = document.getElementById('videoAnalysisContent');
    if (!container) return;
    let html = '';
    if (analysis.theme) html += '<p><strong>🎯 视频主题：</strong>' + analysis.theme + '</p>';
    if (analysis.summary) html += '<p><strong>📝 内容概述：</strong>' + analysis.summary + '</p>';
    if (analysis.key_scenes && analysis.key_scenes.length) {
        html += '<p><strong>🎬 关键场景：</strong></p><ul>';
        analysis.key_scenes.forEach(s => html += '<li>' + s + '</li>');
        html += '</ul>';
    }
    if (analysis.script_points) html += '<p><strong>💬 口播/文案要点：</strong>' + analysis.script_points + '</p>';
    if (analysis.takeaways) html += '<p><strong>✨ 文案可借鉴点：</strong>' + analysis.takeaways + '</p>';
    if (analysis.adaptation_suggestion) html += '<p><strong>🔄 适配建议：</strong>' + analysis.adaptation_suggestion + '</p>';
    if (analysis.raw_analysis) html += '<pre style="white-space:pre-wrap;font-size:12px">' + analysis.raw_analysis + '</pre>';
    container.innerHTML = html || JSON.stringify(analysis, null, 2);
    document.getElementById('videoAnalysisResult').style.display = 'block';
}

async function analyzeVideoUrl() {
    const url = document.getElementById('videoAnalyzeUrl')?.value?.trim();
    const cfg = getVideoConfig();
    if (!url) { showToast('请输入视频链接', 'error'); return; }
    if (!cfg.api_key) { showToast('请输入视觉模型 API Key', 'error'); return; }

    showVideoAnalyzeStatus('正在下载视频并提取关键帧...', 'info');
    document.getElementById('videoAnalysisResult').style.display = 'none';
    document.getElementById('btnAnalyzeVideoUrl').disabled = true;

    try {
        const resp = await fetch('/api/analyze-video-url', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ url, ...cfg, max_frames: 8 }),
        });
        const data = await resp.json();
        if (data.success) {
            showVideoAnalyzeStatus('视频分析完成（提取 ' + data.frames_extracted + ' 帧）', 'success');
            renderVideoAnalysis(data.analysis || {});
        } else {
            showVideoAnalyzeStatus('分析失败：' + (data.error || '未知错误'), 'error');
        }
    } catch (e) {
        showVideoAnalyzeStatus('请求失败：' + e.message, 'error');
    } finally {
        document.getElementById('btnAnalyzeVideoUrl').disabled = false;
    }
}

async function analyzeVideoFile() {
    const input = document.getElementById('videoFileInput');
    if (!input || !input.files || !input.files[0]) return;
    const cfg = getVideoConfig();
    if (!cfg.api_key) { showToast('请输入视觉模型 API Key', 'error'); return; }

    const file = input.files[0];
    showVideoAnalyzeStatus('正在上传视频并提取关键帧...', 'info');
    document.getElementById('videoAnalysisResult').style.display = 'none';

    try {
        const formData = new FormData();
        formData.append('file', file);
        formData.append('api_key', cfg.api_key);
        formData.append('api_base', cfg.api_base);
        formData.append('model', cfg.model);
        formData.append('max_frames', '8');

        const resp = await fetch('/api/analyze-video', { method: 'POST', body: formData });
        const data = await resp.json();
        if (data.success) {
            showVideoAnalyzeStatus('视频分析完成（提取 ' + data.frames_extracted + ' 帧）', 'success');
            renderVideoAnalysis(data.analysis || {});
        } else {
            showVideoAnalyzeStatus('分析失败：' + (data.error || '未知错误'), 'error');
        }
    } catch (e) {
        showVideoAnalyzeStatus('请求失败：' + e.message, 'error');
    }
}

function pasteVideoAnalysisToReference() {
    const content = document.getElementById('videoAnalysisContent')?.innerText;
    if (content) {
        const ta = document.getElementById('referenceText');
        if (ta) {
            ta.value = content;
            showToast('视频分析结果已填入对标文案', 'success');
        }
    }
}

function transcribeVideo() {
    const url = document.getElementById('videoUrlInput').value.trim();
    if (!url) { showToast('请输入视频链接', 'error'); return; }

    const status = document.getElementById('transcribeStatus');
    const btn = document.getElementById('btnTranscribe');
    btn.disabled = true; btn.textContent = '转写中...';
    status.style.display = 'block'; status.className = 'search-status loading';
    status.textContent = '正在下载视频并转写文字，请耐心等待（可能需要几分钟）...';

    fetch('/api/transcribe-url', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ url: url })
    })
    .then(r => r.json())
    .then(data => {
        btn.disabled = false; btn.textContent = '转写';
        if (data.success && data.text) {
            status.className = 'search-status info';
            status.textContent = '转写成功，文字稿已填入对标文案区';
            document.getElementById('referenceText').value = data.text;
            showToast('转写完成');
        } else {
            status.className = 'search-status error';
            status.innerHTML = '转写失败: ' + (data.error || '') + '<br><span style="font-size:12px;color:#888">提示：需要安装 yt-dlp + faster-whisper（或配置通义听悟 Key）</span>';
        }
    })
    .catch(err => { btn.disabled=false; btn.textContent='转写'; status.className='search-status error'; status.textContent='转写失败: '+err.message; });
}

function transcribeVideoFile() {
    const input = document.getElementById('mediaFileInput');
    const file = input.files[0];
    if (!file) return;

    const status = document.getElementById('transcribeStatus');
    status.style.display = 'block'; status.className = 'search-status loading';
    status.textContent = '正在上传并转写 ' + file.name + '...';

    const fd = new FormData();
    fd.append('file', file);

    fetch('/api/transcribe-media', { method: 'POST', body: fd })
    .then(r => r.json())
    .then(data => {
        if (data.success && data.text) {
            status.className = 'search-status info';
            status.textContent = '转写成功，文字稿已填入对标文案区';
            document.getElementById('referenceText').value = data.text;
            showToast('转写完成');
        } else {
            status.className = 'search-status error';
            status.textContent = '转写失败: ' + (data.error || '未知错误');
        }
    })
    .catch(err => { status.className='search-status error'; status.textContent='转写失败: '+err.message; });
}

function importDataSource() {
    const filePath = document.getElementById('dataFilePathInput').value.trim();
    if (!filePath) { showToast('请输入文件路径', 'error'); return; }

    const status = document.getElementById('importStatus');
    status.style.display = 'block'; status.className = 'search-status loading';
    status.textContent = '正在解析文件...';

    fetch('/api/import-dataservice', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ file_path: filePath })
    })
    .then(r => r.json())
    .then(data => {
        if (data.success && data.count > 0) {
            status.className = 'search-status info';
            status.textContent = '导入成功，共 ' + data.count + ' 条对标文案';
            if (data.items && data.items.length > 0) {
                document.getElementById('referenceText').value = data.items[0].content;
                showToast('已导入 ' + data.count + ' 条，首条已填入文案区');
            }
        } else {
            status.className = 'search-status error';
            status.textContent = data.error || '导入失败';
        }
    })
    .catch(err => { status.className='search-status error'; status.textContent='导入失败: '+err.message; });
}

// ==================== 平台登录引导 ====================

function openLoginGuide() {
    const keyword = document.getElementById('searchKeyword')?.value || '';
    const modal = document.getElementById('loginGuideModal');
    modal.style.display = 'flex';

    showLoading('加载平台引导...');

    fetch(`/api/platform-login-guides?keyword=${encodeURIComponent(keyword)}`)
        .then(r => r.json())
        .then(data => {
            hideLoading();
            if (data.success) {
                renderLoginGuides(data.guides);
            }
        })
        .catch(() => hideLoading());
}

function closeLoginGuide() {
    document.getElementById('loginGuideModal').style.display = 'none';
}

function renderLoginGuides(guides) {
    const container = document.getElementById('loginGuideContent');
    let html = '';

    Object.entries(guides).forEach(([platform, info]) => {
        html += `
        <div class="login-guide-card">
            <div class="guide-header">
                <span class="guide-icon">${info.icon}</span>
                <span class="guide-name">${info.name}</span>
                <a href="${info.login_url}" target="_blank" class="btn-open-platform">🔗 打开${info.name}</a>
            </div>
            ${info.search_url ? `<div class="guide-search"><a href="${info.search_url}" target="_blank" class="btn-search-platform">🔍 搜索关键词</a></div>` : ''}
            <div class="guide-steps">
                ${info.guide.map(step => `<p class="guide-step">${step}</p>`).join('')}
            </div>
            <div class="guide-tips">${info.tips}</div>
            ${info.search_tips ? `<div class="guide-search-tips">💡 ${info.search_tips}</div>` : ''}
        </div>`;
    });

    container.innerHTML = html;
}

// ==================== 模块间数据传递快捷按钮 ====================

function sendCopyToOptimize(sourceId) {
    const text = document.getElementById(sourceId)?.textContent?.trim();
    if (!text) {
        showToast('没有可发送的文案', 'error');
        return;
    }
    document.getElementById('originalCopy').value = text;
    switchModule(3);
    showToast('已发送到模块3，可直接优化');
}

function sendCopyToAdapt(sourceId) {
    const text = document.getElementById(sourceId)?.textContent?.trim();
    if (!text) {
        showToast('没有可发送的文案', 'error');
        return;
    }
    document.getElementById('adaptCopyInput').value = text;
    const platform = document.getElementById('platformSelect1')?.value || '小红书';
    document.getElementById('sourcePlatform').value = platform;
    switchModule(4);
    showToast('已发送到模块4');
}

function sendIntegrationToModule2() {
    if (!STATE.exports.integration) {
        showToast('请先在模块1完成信息整合', 'error');
        return;
    }
    const integration = STATE.exports.integration;
    if (integration.product_profile?.core_advantage) {
        document.getElementById('dim2_selling').value = integration.product_profile.core_advantage;
    }
    if (integration.key_messages?.length) {
        document.getElementById('dim2_pain').value = integration.key_messages.slice(0, 2).join('；');
    }
    switchModule(2);
    showToast('产品信息已引入模块2');
}

function sendIntegrationToModule3() {
    if (!STATE.exports.integration) {
        showToast('请先在模块1完成信息整合', 'error');
        return;
    }
    const integration = STATE.exports.integration;
    if (integration.product_profile?.core_advantage) {
        document.getElementById('dim3_selling').value = integration.product_profile.core_advantage;
    }
    switchModule(3);
    showToast('产品信息已引入模块3');
}

// ==================== 配置弹窗 ====================

function openSettings() {
    const modal = document.getElementById('settingsModal');
    modal.style.display = 'flex';
    switchSettingsTab('api');
    loadPromptConfig();

    // 加载当前配置
    fetch('/api/llm-config')
        .then(r => r.json())
        .then(data => {
            if (data.success) {
                const cfg = data.config;
                document.getElementById('cfgApiBase').value = cfg.api_base || '';
                // 脱敏 Key 不填入输入框，防止用户误存假 Key
                const keyVal = cfg.api_key || '';
                if (keyVal && !keyVal.includes('****')) {
                    document.getElementById('cfgApiKey').value = keyVal;
                    document.getElementById('cfgApiKey').placeholder = 'sk-...';
                } else {
                    document.getElementById('cfgApiKey').value = '';
                    document.getElementById('cfgApiKey').placeholder = keyVal ? '已保存（留空则不修改）' : 'sk-...';
                }
                document.getElementById('cfgProtocol').value = cfg.api_protocol || 'openai';
                document.getElementById('cfgAuthHeader').value = cfg.api_auth_header || '';
                document.getElementById('cfgModel').value = cfg.model || '';
                document.getElementById('cfgVisionModel').value = cfg.vision_model || '';
                document.getElementById('cfgTemperature').value = cfg.temperature || 0.8;
                document.getElementById('cfgMaxTokens').value = cfg.max_tokens || 4096;
                document.getElementById('tempVal').textContent = cfg.temperature || 0.8;
                document.getElementById('cfgPreset').value = '';

                // 填充配置记忆下拉
                const select = document.getElementById('cfgProfileSelect');
                select.innerHTML = '';
                const profiles = data.profiles || [];
                profiles.forEach(p => {
                    const opt = document.createElement('option');
                    opt.value = p.name;
                    opt.textContent = (p.active ? '● ' : '○ ') + p.name + ' (' + p.model + ')';
                    if (p.active) opt.selected = true;
                    select.appendChild(opt);
                });

                // 更新提示文本
                onProtocolChange();

                // 环境变量提示
                if (cfg.has_env_key) {
                    document.getElementById('envNotice').style.display = 'block';
                    document.getElementById('cfgApiKey').placeholder = '已通过环境变量设置（优先使用）';
                    document.getElementById('cfgApiKey').disabled = true;
                } else {
                    document.getElementById('envNotice').style.display = 'none';
                    document.getElementById('cfgApiKey').disabled = false;
                }
            }
        })
        .catch(() => showToast('加载配置失败', 'error'));
}

function closeSettings() {
    document.getElementById('settingsModal').style.display = 'none';
    document.getElementById('testResult').style.display = 'none';
}

// ==================== 配置记忆 ====================

function onProfileSwitch() {
    const name = document.getElementById('cfgProfileSelect').value;
    if (!name) return;

    if (!confirm(`切换到配置「${name}」？当前未保存的修改将丢失。`)) {
        // 恢复选择
        openSettings();
        return;
    }

    fetch('/api/llm-config/switch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ profile_name: name })
    })
    .then(r => r.json())
    .then(data => {
        if (data.success) {
            showToast(data.message);
            openSettings();
            checkApiStatus();
        } else {
            showToast(data.error || '切换失败', 'error');
        }
    });
}

function saveAsProfile() {
    const name = document.getElementById('cfgProfileName').value.trim();
    if (!name) {
        showToast('请输入配置名称', 'error');
        return;
    }

    const config = {
        profile_name: name,
        api_protocol: document.getElementById('cfgProtocol').value,
        api_base: document.getElementById('cfgApiBase').value.trim(),
        api_auth_header: document.getElementById('cfgAuthHeader').value.trim(),
        model: document.getElementById('cfgModel').value.trim(),
        vision_model: document.getElementById('cfgVisionModel').value.trim(),
        temperature: parseFloat(document.getElementById('cfgTemperature').value),
        max_tokens: parseInt(document.getElementById('cfgMaxTokens').value) || 4096
    };

    const apiKey = document.getElementById('cfgApiKey').value.trim();
    if (apiKey && apiKey !== '****' && !document.getElementById('cfgApiKey').disabled) {
        config.api_key = apiKey;
    }

    showLoading('正在保存...');

    fetch('/api/llm-config/save-as', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config)
    })
    .then(r => r.json())
    .then(data => {
        hideLoading();
        if (data.success) {
            showToast(data.message);
            document.getElementById('cfgProfileName').value = '';
            openSettings();
            checkApiStatus();
        } else {
            showToast(data.error || '保存失败', 'error');
        }
    })
    .catch(err => {
        hideLoading();
        showToast('保存失败: ' + err.message, 'error');
    });
}

function deleteProfile() {
    const name = document.getElementById('cfgProfileSelect').value;
    if (!name) return;

    if (!confirm(`确定要删除配置「${name}」吗？此操作不可撤销。`)) return;

    fetch('/api/llm-config/profiles/' + encodeURIComponent(name), {
        method: 'DELETE'
    })
    .then(r => r.json())
    .then(data => {
        if (data.success) {
            showToast(data.message);
            openSettings();
            checkApiStatus();
        } else {
            showToast(data.error || '删除失败', 'error');
        }
    });
}

function toggleApiKeyVisibility() {
    const input = document.getElementById('cfgApiKey');
    input.type = input.type === 'password' ? 'text' : 'password';
}

function saveLLMConfig() {
    const apiKey = document.getElementById('cfgApiKey').value.trim();

    const config = {
        api_protocol: document.getElementById('cfgProtocol').value,
        api_base: document.getElementById('cfgApiBase').value.trim(),
        api_auth_header: document.getElementById('cfgAuthHeader').value.trim(),
        model: document.getElementById('cfgModel').value.trim(),
        vision_model: document.getElementById('cfgVisionModel').value.trim(),
        temperature: parseFloat(document.getElementById('cfgTemperature').value),
        max_tokens: parseInt(document.getElementById('cfgMaxTokens').value) || 4096
    };

    if (apiKey && apiKey !== '****' && !document.getElementById('cfgApiKey').disabled) {
        config.api_key = apiKey;
    }

    // 至少需要 API 地址
    if (!config.api_base) {
        showToast('请填写 API 地址', 'error');
        return;
    }

    showLoading('正在保存配置...');

    fetch('/api/llm-config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config)
    })
    .then(r => r.json())
    .then(data => {
        hideLoading();
        if (data.success) {
            showToast('配置已保存并生效！');
            checkApiStatus();
            // 清空密码输入框（已保存到文件）
            if (!document.getElementById('cfgApiKey').disabled) {
                document.getElementById('cfgApiKey').value = '';
                document.getElementById('cfgApiKey').placeholder = '已保存（留空则不修改）';
            }
        } else {
            showToast(data.error || '保存失败', 'error');
        }
    })
    .catch(err => {
        hideLoading();
        showToast('保存失败: ' + err.message, 'error');
    });
}

async function testLLMConnection() {
    const btn = document.getElementById('btnTest');
    const resultDiv = document.getElementById('testResult');
    const apiKey = document.getElementById('cfgApiKey').value.trim();

    // 收集界面当前参数，即时测试（无需先点保存）
    const payload = {
        api_protocol: document.getElementById('cfgProtocol').value,
        api_base: document.getElementById('cfgApiBase').value.trim(),
        api_auth_header: document.getElementById('cfgAuthHeader').value.trim(),
        model: document.getElementById('cfgModel').value.trim()
    };
    if (apiKey && apiKey !== '****' && !document.getElementById('cfgApiKey').disabled) {
        payload.api_key = apiKey;
    }

    resultDiv.style.display = 'block';
    if (!payload.api_base) {
        resultDiv.className = 'test-result fail';
        resultDiv.textContent = '❌ 请先填写 API 地址';
        showToast('请先填写 API 地址', 'error');
        return;
    }

    btn.disabled = true;
    const oldText = btn.textContent;
    btn.textContent = '⏳ 测试中...';
    resultDiv.className = 'test-result loading';
    resultDiv.textContent = '⏳ 正在连接 API，请稍候（最多 15 秒）...';

    try {
        const resp = await fetch('/api/llm-test', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        const data = await resp.json();
        if (data.success) {
            resultDiv.className = 'test-result success';
            let msg = '✅ 连接成功！API 工作正常。';
            if (data.models && data.models.length > 0) {
                msg += '\n可用模型: ' + data.models.join(', ');
            }
            resultDiv.innerText = msg;  // innerText 保留换行
            showToast('✅ 连接成功', 'success');
            checkApiStatus();
        } else {
            resultDiv.className = 'test-result fail';
            resultDiv.textContent = '❌ ' + (data.error || '连接失败');
            showToast('连接失败：' + (data.error || '未知错误'), 'error');
        }
    } catch (err) {
        resultDiv.className = 'test-result fail';
        resultDiv.textContent = '❌ 连接失败: ' + err.message;
        showToast('连接失败: ' + err.message, 'error');
    } finally {
        btn.disabled = false;
        btn.textContent = oldText;
        resultDiv.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
}

// ==================== 协议切换 & 预设 ====================

const PRESETS = {
    'deepseek': {
        api_protocol: 'openai',
        api_base: 'https://api.deepseek.com/v1',
        api_auth_header: '',
        model: 'deepseek-chat',
        vision_model: 'deepseek-chat',
        _note: 'DeepSeek 官方 API，标准 Bearer 认证'
    },
    'siliconflow': {
        api_protocol: 'openai',
        api_base: 'https://api.siliconflow.cn/v1',
        api_auth_header: '',
        model: 'Qwen/Qwen3-235B-A22B',
        vision_model: 'Qwen/Qwen2.5-VL-72B-Instruct',
        _note: '硅基流动 API，支持 Qwen/DeepSeek/GLM 等模型'
    },
    'qwen': {
        api_protocol: 'openai',
        api_base: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
        api_auth_header: '',
        model: 'qwen-plus',
        vision_model: 'qwen-vl-plus',
        _note: '通义千问官方 API，标准 Bearer 认证'
    },
    'mimo-openai': {
        api_protocol: 'openai',
        api_base: 'https://api.xiaomimimo.com/v1',
        api_auth_header: 'api-key',
        model: 'mimo-v2.5-pro',
        vision_model: 'mimo-v2.5-pro',
        _note: '小米 MiMo 官方 API，使用 api-key 头认证，非 Bearer'
    },
    'mimo-anthropic': {
        api_protocol: 'anthropic',
        api_base: 'https://api.xiaomimimo.com/anthropic',
        api_auth_header: 'api-key',
        model: 'mimo-v2.5-pro',
        vision_model: 'mimo-v2.5-pro',
        _note: '小米 MiMo Anthropic 兼容模式，使用 api-key 头认证'
    }
};

function onProtocolChange() {
    const protocol = document.getElementById('cfgProtocol').value;
    const hint = document.getElementById('apiBaseHint');
    if (protocol === 'anthropic') {
        hint.textContent = 'Anthropic 协议：地址直接填域名，系统会自动追加 /messages';
        if (!document.getElementById('cfgModel').value || document.getElementById('cfgModel').value === 'gpt-4o') {
            document.getElementById('cfgModel').placeholder = 'claude-sonnet-4-20250514';
            document.getElementById('cfgVisionModel').placeholder = 'claude-sonnet-4-20250514';
        }
    } else {
        hint.textContent = 'OpenAI 协议用 /v1 结尾，Anthropic 协议直接填域名';
        document.getElementById('cfgModel').placeholder = 'gpt-4o';
        document.getElementById('cfgVisionModel').placeholder = 'gpt-4o';
    }
}

function onPresetChange() {
    const presetKey = document.getElementById('cfgPreset').value;
    if (!presetKey || !PRESETS[presetKey]) return;

    const preset = PRESETS[presetKey];
    document.getElementById('cfgProtocol').value = preset.api_protocol;
    document.getElementById('cfgApiBase').value = preset.api_base;
    document.getElementById('cfgAuthHeader').value = preset.api_auth_header || '';
    document.getElementById('cfgModel').value = preset.model;
    document.getElementById('cfgVisionModel').value = preset.vision_model;
    onProtocolChange();

    // 显示预设提示
    const hint = document.getElementById('apiBaseHint');
    if (preset._note) {
        hint.textContent = '⚠️ ' + preset._note;
        hint.style.color = '#92400e';
    } else {
        hint.style.color = '';
    }
}

// 点击遮罩层关闭弹窗
document.addEventListener('click', (e) => {
    if (e.target.id === 'settingsModal') {
        closeSettings();
    }
});

// ==================== 设置 Tab 切换 ====================
function switchSettingsTab(tab) {
    const api = document.getElementById('settingsPaneApi');
    const persona = document.getElementById('settingsPanePersona');
    const btnApi = document.getElementById('tabBtnApi');
    const btnP = document.getElementById('tabBtnPersona');
    if (!api || !persona) return;
    const isApi = tab === 'api';
    api.style.display = isApi ? 'block' : 'none';
    persona.style.display = isApi ? 'none' : 'block';
    if (btnApi) btnApi.classList.toggle('active', isApi);
    if (btnP) btnP.classList.toggle('active', !isApi);
    if (!isApi) loadPromptConfig();
}

// ==================== 模块人设 / 系统提示词 / 技能（v2.4） ====================
let _promptConfig = null;
let _currentPromptModule = 'm1';

function _esc(s) {
    return String(s == null ? '' : s)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

async function loadPromptConfig() {
    try {
        const r = await fetch('/api/prompt-config');
        const d = await r.json();
        if (!d.success) { showToast('加载人设配置失败', 'error'); return; }
        _promptConfig = d.config;
        if (!_promptConfig[_currentPromptModule]) _currentPromptModule = 'm1';
        renderPersonaModuleList();
        renderPersonaMain();
    } catch (e) { showToast('加载人设配置失败: ' + e.message, 'error'); }
}

function renderPersonaModuleList() {
    const box = document.getElementById('personaModuleList');
    if (!box || !_promptConfig) return;
    box.innerHTML = '';
    Object.keys(_promptConfig).forEach(mid => {
        const m = _promptConfig[mid];
        const b = document.createElement('button');
        b.type = 'button';
        b.className = 'persona-module-btn' + (mid === _currentPromptModule ? ' active' : '');
        b.textContent = m.module_label || mid;
        b.onclick = () => selectPromptModule(mid);
        box.appendChild(b);
    });
}

function selectPromptModule(mid) {
    _currentPromptModule = mid;
    renderPersonaModuleList();
    renderPersonaMain();
}

function renderPersonaMain() {
    const main = document.getElementById('personaMain');
    if (!main || !_promptConfig) return;
    const m = _promptConfig[_currentPromptModule];
    if (!m) { main.innerHTML = '<p class="persona-loading">无配置</p>'; return; }
    let html = '';
    Object.keys(m.slots).forEach(slot => {
        const s = m.slots[slot];
        const customized = s.system_prompt && s.system_prompt.trim();
        const defShort = (s.default_system || '该环节人设写在任务中，可在此补充额外要求，或用下方技能增强。');
        html += '<div class="slot-block">' +
            '<div class="slot-head"><span class="slot-title">🎭 ' + _esc(s.label) + ' · 系统提示词 ' +
            (customized ? '<span class="slot-badge">已自定义</span>' : '') + '</span>' +
            '<span class="slot-actions">' +
            '<button class="btn-mini" onclick="saveSlotPrompt(\'' + slot + '\')">💾 保存</button>' +
            '<button class="btn-mini" onclick="resetSlotPrompt(\'' + slot + '\')">↩️ 恢复内置</button>' +
            '</span></div>' +
            '<textarea class="slot-textarea" id="slot_' + slot + '" placeholder="' +
            _esc(s.default_system || '（该环节无独立系统提示词，可在此写入额外要求，或依赖下方技能）') + '">' +
            _esc(s.system_prompt || '') + '</textarea>' +
            '<div class="slot-default-hint">留空 ＝ 使用内置人设。内置默认：' + _esc(defShort.slice(0, 110)) + '…</div></div>';
    });
    html += '<div class="skills-block"><div class="skills-head">🧰 绑定到本模块的技能（仅对【' +
        _esc(m.module_label) + '】生效）</div><div id="skillList"></div>' +
        '<div class="add-skill-row">' +
        '<input type="text" id="newSkillName" placeholder="技能名称，如：高转化口播风格">' +
        '<button class="btn-mini" onclick="document.getElementById(\'skillFileInput\').click()">📄 上传 .txt/.md</button>' +
        '<input type="file" id="skillFileInput" accept=".txt,.md,.markdown,.text" style="display:none" onchange="uploadSkillFile(this)">' +
        '<button class="btn-mini" onclick="addPromptSkill()">➕ 添加技能</button></div>' +
        '<textarea class="skill-content-input" id="newSkillContent" placeholder="技能内容：手写，或上传文件后自动填充。运行时会作为附加要求追加到本模块每次 AI 调用。"></textarea></div>';
    main.innerHTML = html;
    renderSkillList();
}

function renderSkillList() {
    const box = document.getElementById('skillList');
    if (!box || !_promptConfig) return;
    const m = _promptConfig[_currentPromptModule];
    const skills = m.skills || [];
    if (!skills.length) { box.innerHTML = '<div class="slot-default-hint">尚未绑定技能。</div>'; return; }
    box.innerHTML = skills.map((s, idx) =>
        '<div class="skill-item"><div style="min-width:0">' +
        '<div class="skill-item-name">🧩 ' + _esc(s.name) + '</div>' +
        '<div class="skill-item-content">' + _esc(s.content) + '</div></div>' +
        '<button class="skill-del" onclick="removePromptSkillByIndex(' + idx + ')">删除</button></div>'
    ).join('');
}

async function saveSlotPrompt(slot) {
    const ta = document.getElementById('slot_' + slot);
    if (!ta) return;
    const system_prompt = ta.value;
    try {
        const r = await fetch('/api/prompt-config/' + _currentPromptModule, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ slot, system_prompt })
        });
        const d = await r.json();
        if (d.success) {
            showToast('已保存');
            _promptConfig[_currentPromptModule].slots[slot].system_prompt = system_prompt;
            renderPersonaMain();
        } else showToast(d.error || '保存失败', 'error');
    } catch (e) { showToast('保存失败: ' + e.message, 'error'); }
}

async function resetSlotPrompt(slot) {
    if (!confirm('恢复为内置人设？当前自定义内容将被清空。')) return;
    try {
        const r = await fetch('/api/prompt-config/' + _currentPromptModule, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ slot, system_prompt: '' })
        });
        const d = await r.json();
        if (d.success) { showToast('已恢复内置'); loadPromptConfig(); }
        else showToast(d.error || '操作失败', 'error');
    } catch (e) { showToast('操作失败: ' + e.message, 'error'); }
}

function uploadSkillFile(input) {
    const f = input.files && input.files[0];
    if (!f) return;
    const reader = new FileReader();
    reader.onload = () => {
        const base = f.name.replace(/\.(txt|md|markdown|text)$/i, '');
        const nameInput = document.getElementById('newSkillName');
        const contentInput = document.getElementById('newSkillContent');
        if (nameInput && !nameInput.value) nameInput.value = base;
        if (contentInput) contentInput.value = String(reader.result || '');
        showToast('文件已读取，点「添加技能」完成绑定');
        input.value = '';
    };
    reader.readAsText(f, 'utf-8');
}

async function addPromptSkill() {
    const name = document.getElementById('newSkillName').value.trim();
    const content = document.getElementById('newSkillContent').value.trim();
    if (!name) { showToast('请填写技能名称', 'error'); return; }
    if (!content) { showToast('请填写或上传技能内容', 'error'); return; }
    try {
        const r = await fetch('/api/prompt-config/' + _currentPromptModule + '/skills', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, content })
        });
        const d = await r.json();
        if (d.success) {
            showToast('技能已绑定');
            document.getElementById('newSkillName').value = '';
            document.getElementById('newSkillContent').value = '';
            loadPromptConfig();
        } else showToast(d.error || '添加失败', 'error');
    } catch (e) { showToast('添加失败: ' + e.message, 'error'); }
}

function removePromptSkillByIndex(idx) {
    const m = _promptConfig && _promptConfig[_currentPromptModule];
    const s = m && m.skills && m.skills[idx];
    if (!s) return;
    removePromptSkill(s.name);
}

async function removePromptSkill(name) {
    if (!confirm('删除技能「' + name + '」？')) return;
    try {
        const r = await fetch('/api/prompt-config/' + _currentPromptModule +
            '/skills/' + encodeURIComponent(name), { method: 'DELETE' });
        const d = await r.json();
        if (d.success) { showToast('已删除'); loadPromptConfig(); }
        else showToast(d.error || '删除失败', 'error');
    } catch (e) { showToast('删除失败: ' + e.message, 'error'); }
}

async function resetCurrentPromptModule() {
    if (!confirm('清空该模块全部自定义提示词与技能，恢复内置默认？')) return;
    try {
        const r = await fetch('/api/prompt-config/' + _currentPromptModule + '/reset', { method: 'POST' });
        const d = await r.json();
        if (d.success) { showToast('已恢复默认'); loadPromptConfig(); }
        else showToast(d.error || '操作失败', 'error');
    } catch (e) { showToast('操作失败: ' + e.message, 'error'); }
}

// ==================== 模块级大模型配置（v2.3 新增） ====================

let _currentModuleConfigId = null;

async function openModuleConfig(moduleId) {
    _currentModuleConfigId = moduleId;
    const names = { m1: '图文整合（M1）', m2: '对标改写（M2）', m3: '优化分镜（M3）', m4: '多平台适配（M4）' };
    document.getElementById('moduleConfigTitle').textContent = names[moduleId] + ' - 大模型配置';

    // 加载当前配置
    try {
        const resp = await fetch('/api/module-configs/' + moduleId);
        const data = await resp.json();
        if (data.success && data.config) {
            const cfg = data.config;
            const source = cfg._source || 'default';
            if (source === 'custom') {
                document.getElementById('moduleConfigMode').value = 'custom';
                document.getElementById('moduleConfigApiBase').value = cfg.api_base || '';
                document.getElementById('moduleConfigApiKey').value = '';
                document.getElementById('moduleConfigModel').value = cfg.model || '';
                document.getElementById('moduleConfigTemp').value = cfg.temperature || 0.8;
                document.getElementById('moduleConfigMaxTokens').value = cfg.max_tokens || 4096;
            } else if (source.startsWith('profile:')) {
                document.getElementById('moduleConfigMode').value = 'profile';
                // profile name 从 source 中提取
            } else {
                document.getElementById('moduleConfigMode').value = 'default';
            }
        }
    } catch (e) { console.warn('加载模块配置失败', e); }

    // 加载 profile 列表
    try {
        const resp = await fetch('/api/llm-profiles');
        const data = await resp.json();
        const select = document.getElementById('moduleConfigProfileSelect');
        select.innerHTML = '';
        (data.profiles || []).forEach(p => {
            const opt = document.createElement('option');
            opt.value = p.name; opt.textContent = p.name + ' (' + p.model + ')';
            select.appendChild(opt);
        });
    } catch (e) {}

    toggleModuleConfigMode();
    document.getElementById('moduleConfigModal').style.display = 'flex';
}

function closeModuleConfig() {
    document.getElementById('moduleConfigModal').style.display = 'none';
    _currentModuleConfigId = null;
}

function toggleModuleConfigMode() {
    const mode = document.getElementById('moduleConfigMode').value;
    document.getElementById('moduleConfigProfileSection').style.display = mode === 'profile' ? 'block' : 'none';
    document.getElementById('moduleConfigCustomSection').style.display = mode === 'custom' ? 'block' : 'none';
    const hints = {
        default: '使用全局默认配置时，本模块将跟随系统设置的激活配置档。',
        profile: '选择一个已保存的配置档作为本模块的大模型配置。',
        custom: '自定义本模块独立的 API 地址、Key 和模型，不影响全局配置。'
    };
    document.getElementById('moduleConfigHint').textContent = hints[mode] || '';
}

async function saveModuleConfig() {
    if (!_currentModuleConfigId) return;
    const mode = document.getElementById('moduleConfigMode').value;
    const body = { mode };

    if (mode === 'profile') {
        body.profile = document.getElementById('moduleConfigProfileSelect').value;
    } else if (mode === 'custom') {
        body.custom = {
            api_base: document.getElementById('moduleConfigApiBase').value.trim(),
            api_key: document.getElementById('moduleConfigApiKey').value.trim(),
            model: document.getElementById('moduleConfigModel').value.trim(),
            temperature: parseFloat(document.getElementById('moduleConfigTemp').value) || 0.8,
            max_tokens: parseInt(document.getElementById('moduleConfigMaxTokens').value) || 4096,
        };
    }

    try {
        const resp = await fetch('/api/module-configs/' + _currentModuleConfigId, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
        });
        const data = await resp.json();
        if (data.success) {
            showToast('模块配置已保存', 'success');
            closeModuleConfig();
        } else {
            showToast('保存失败：' + (data.error || '未知错误'), 'error');
        }
    } catch (e) {
        showToast('保存失败：' + e.message, 'error');
    }
}

// 获取模块配置（供各生成函数调用）
async function getModuleConfigForRequest(moduleId) {
    try {
        const resp = await fetch('/api/module-configs/' + moduleId);
        const data = await resp.json();
        if (data.success && data.config && data.config._source !== 'default') {
            // 返回模块配置的关键字段
            return {
                module_id: moduleId,
                _module_config: {
                    api_base: data.config.api_base,
                    api_key: data.config.api_key,
                    model: data.config.model,
                    temperature: data.config.temperature,
                    max_tokens: data.config.max_tokens,
                    api_protocol: data.config.api_protocol,
                }
            };
        }
    } catch (e) {}
    return {};
}

