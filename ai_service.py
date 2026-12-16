"""
AI 服务模块：封装 DeepSeek API 调用
功能：
  1. generate_criteria()  - 根据技能点描述生成可量化的评价标准
  2. ai_grade_work()      - 根据评价标准对学生作品自动评分并生成评语
"""
import json
import openai
from config import DEEPSEEK_API_KEY, DEEPSEEK_BASE_URL, DEEPSEEK_MODEL


def _get_client():
    """获取 OpenAI 兼容客户端（对接 DeepSeek）"""
    if not DEEPSEEK_API_KEY or DEEPSEEK_API_KEY == "your_deepseek_api_key_here":
        return None
    return openai.OpenAI(
        api_key=DEEPSEEK_API_KEY,
        base_url=DEEPSEEK_BASE_URL,
    )


def is_ai_available():
    """检查 AI 服务是否可用"""
    return _get_client() is not None


def generate_criteria(skill_name: str, skill_desc: str, task_title: str, task_desc: str = "") -> str:
    """
    根据技能点描述和任务要求，AI 生成具体的、可量化的评价标准
    返回评价标准文本（含职业素养监控要求）
    """
    client = _get_client()
    if client is None:
        return _fallback_criteria(skill_name, skill_desc)

    prompt = f"""你是一位高职教育评价专家。请根据以下技能点和实操任务，生成具体、可量化、可操作的评价标准。
要求：
1. 评价标准必须可观察、可测量，避免主观模糊描述
2. 必须包含职业素养方面的评价要点（如规范意识、安全操作、团队协作、创新思维等）
3. 按要点分条列出，每条说明"达标表现"与"扣分情形"
4. 总分为100分，给出各要点的建议分值占比

技能点名称：{skill_name}
技能点描述：{skill_desc}
实操任务：{task_title}
任务说明：{task_desc}

请直接输出评价标准文本，不要多余解释。"""

    try:
        resp = client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.7,
            max_tokens=1500,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        return f"[AI 生成失败：{str(e)}]\n\n{_fallback_criteria(skill_name, skill_desc)}"


def generate_dimension_points(dimension: str, max_score: float, skill_names=None,
                              task_title: str = "", task_desc: str = "") -> str:
    """按评分维度生成评分要点（观察点、达标表现、扣分情形）"""
    client = _get_client()
    skills = "、".join(skill_names or []) or "未指定"
    if client is None:
        return _fallback_dimension_points(dimension, max_score, skills)

    prompt = f"""你是一位高职教育评价专家。请为一个评分维度编写可直接使用的评分要点。

评分维度：{dimension}
维度分值：{max_score} 分（满分，非百分制换算）
关联技能点：{skills}
所属任务：{task_title}
任务说明：{task_desc}

要求：
1. 列出 3—5 条可观察、可测量的评分要点，每条给出建议分值，合计等于 {max_score} 分
2. 每条写明"达标表现"与"扣分情形"
3. 紧扣关联技能点，能据此判断技能掌握程度
4. 语言简洁，直接输出要点文本，不要标题和多余解释

输出示例：
1. 要点名称（建议 X 分）：达标表现为……；出现……扣分。"""

    try:
        resp = client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.6,
            max_tokens=800,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        return f"[AI 生成失败：{str(e)}]\n\n{_fallback_dimension_points(dimension, max_score, skills)}"


def _fallback_dimension_points(dimension: str, max_score: float, skills: str) -> str:
    a = round(max_score * 0.4, 1)
    b = round(max_score * 0.35, 1)
    c = round(max_score - a - b, 1)
    return (f"1. 完成度（{a} 分）：任务要求的功能/内容全部完成，缺失一项按比例扣分。\n"
            f"2. 正确性（{b} 分）：结果准确、无明显错误，出现错误按严重程度扣分。\n"
            f"3. 规范性（{c} 分）：符合操作规范与职业素养要求，如命名、注释、格式等。")


def ai_grade_dimension(dimension: str, points: str, max_score: float,
                       work_content: str, file_name: str = "") -> dict:
    """按单个评分维度给分，分数范围 0—max_score"""
    client = _get_client()
    if client is None:
        return {"score": 0, "comment": "[AI 服务未配置，请教师手动评分]"}

    content_preview = (work_content or "")[:3000]
    prompt = f"""你是一位严格公正的高职实操评价教师。请按以下评分维度给分。

评分维度：{dimension}（满分 {max_score} 分）
评分要点：
{points}

学生作品文件：{file_name}
学生作品内容：
{content_preview}

要求：
1. 严格按评分要点打分，只评本维度/本技能点，不要评价其他维度
2. 评语必须针对本项独立撰写，指出作品中的具体证据（文件名、代码片段、图表要素等），不得与其他技能点复用同一句评语
3. 若维度名称中带有"技能点说明"，请结合该说明展开分析

请输出 JSON：
{{"score": 分数(0-{max_score}之间的数字), "comment": "针对本项的简要评语，说明得分依据与具体不足"}}

只输出 JSON，不要其他内容。"""

    try:
        resp = client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            max_tokens=600,
            response_format={"type": "json_object"},
        )
        text = resp.choices[0].message.content.strip()
        try:
            result = json.loads(text)
            score = float(result.get("score", 0))
            comment = str(result.get("comment", ""))
        except json.JSONDecodeError:
            import re
            m = re.search(r'"score"\s*:\s*(\d+\.?\d*)', text)
            c = re.search(r'"comment"\s*:\s*"([^"]*)"', text)
            score = float(m.group(1)) if m else 0
            comment = c.group(1) if c else text
        score = max(0.0, min(float(max_score), score))
        return {"score": round(score, 1), "comment": comment}
    except Exception as e:
        return {"score": 0, "comment": f"[AI 评分失败：{str(e)}]"}


def ai_grade_skill(skill_name: str, dimension: str, points: str, max_points: float,
                   work_content: str, file_name: str = "", skill_desc: str = "") -> dict:
    """按技能点给分：该技能点在本评分维度内的分值为 max_points
    评语需针对该技能点独立分析，并结合技能点描述
    """
    title = f"{dimension}－技能点：{skill_name}"
    if skill_desc:
        title += f"（技能点说明：{skill_desc}）"
    return ai_grade_dimension(
        dimension=title,
        points=points or "按该技能点在任务中的实际表现评分",
        max_score=max_points,
        work_content=work_content,
        file_name=file_name,
    )


def _fallback_criteria(skill_name: str, skill_desc: str) -> str:
    """AI 不可用时的兜底评价标准模板"""
    return f"""【{skill_name}】评价标准（系统默认模板，请教师根据实际情况调整）

一、技能操作（60分）
1. 操作流程规范性（20分）：操作步骤完整、顺序正确，无违规操作
   - 达标：流程完整规范
   - 扣分：遗漏关键步骤或顺序错误

2. 操作结果正确性（25分）：最终成果符合任务要求，技术指标达标
   - 达标：成果完全符合要求
   - 扣分：存在技术性错误或指标不达标

3. 问题解决能力（15分）：遇到问题能独立分析并解决
   - 达标：能独立解决实操中的问题
   - 扣分：无法解决常见问题

二、职业素养（40分）
1. 规范与安全意识（15分）：遵守操作规程，注重安全
2. 工作态度与责任心（15分）：认真完成任务，不敷衍
3. 创新与改进意识（10分）：对操作方法有思考和改进

技能点说明：{skill_desc}"""


def ai_grade_work(skill_name: str, criteria: str, work_content: str, file_name: str = "") -> dict:
    """
    AI 根据评价标准对学生作品进行自动评分
    返回: {"score": float, "comment": str}
    """
    client = _get_client()
    if client is None:
        return {"score": 0, "comment": "[AI 服务未配置，请教师手动评分]"}

    # 作品内容过长时截断
    content_preview = work_content[:3000] if work_content else ""
    prompt = f"""你是一位严格公正的高职实操评价教师。请根据以下评价标准，对学生的实操作品进行评分。

技能点：{skill_name}
评价标准：
{criteria}

学生作品文件：{file_name}
学生作品内容：
{content_preview}

请严格按照评价标准评分，并输出 JSON 格式结果：
{{"score": 分数(0-100的数字), "comment": "评语，指出优点、不足与改进建议"}}

只输出 JSON，不要其他内容。"""

    try:
        resp = client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3,
            max_tokens=800,
            response_format={"type": "json_object"},
        )
        result_text = resp.choices[0].message.content.strip()
        # 尝试解析 JSON
        try:
            result = json.loads(result_text)
            score = float(result.get("score", 0))
            comment = str(result.get("comment", ""))
        except json.JSONDecodeError:
            # 解析失败，尝试提取
            import re
            score_match = re.search(r'"score"\s*:\s*(\d+\.?\d*)', result_text)
            comment_match = re.search(r'"comment"\s*:\s*"([^"]*)"', result_text)
            score = float(score_match.group(1)) if score_match else 0
            comment = comment_match.group(1) if comment_match else result_text

        score = max(0, min(100, score))
        return {"score": score, "comment": comment}
    except Exception as e:
        return {"score": 0, "comment": f"[AI 评分失败：{str(e)}]"}


def summarize_mastery(skill_scores: list, dim_scores: list = None) -> str:
    """
    根据各技能点得分与各维度总得分，AI 判断学生技能掌握程度并给出建议
    skill_scores: [{"skill_name": str, "score": float}, ...]（百分制）
    dim_scores:   [{"name": str, "score": float, "max_score": float}, ...]（维度得分）
    """
    client = _get_client()
    if client is None:
        return _fallback_mastery(skill_scores, dim_scores)

    skills_text = "\n".join([f"- {s['skill_name']}: {s['score']}分" for s in skill_scores])
    dim_text = ""
    if dim_scores:
        dim_text = "\n\n各评分维度总得分：\n" + "\n".join([
            f"- {d['name']}: {d['score']:g}/{d['max_score']:g} 分"
            f"（得分率 {round(100 * d['score'] / d['max_score'], 1) if d['max_score'] else 0}%）"
            for d in dim_scores
        ])
    prompt = f"""以下是学生在本次实操中的评分结果：{dim_text}

各技能点得分（满分100）：
{skills_text}

请综合“各维度总得分”和“各技能点得分”分析该学生的技能掌握程度：
1. 先按维度说明整体表现（哪个维度失分最多、哪个维度完成较好），引用维度得分
2. 再指出掌握较好的技能点
3. 指出薄弱技能点（得分低于70分，或维度得分率低于60%）
4. 结合维度失分原因给出针对性的提升建议

请用简洁的语言输出，分点陈述，不要泛泛而谈。"""

    try:
        resp = client.chat.completions.create(
            model=DEEPSEEK_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.5,
            max_tokens=700,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        return f"[分析失败：{str(e)}]\n\n{_fallback_mastery(skill_scores, dim_scores)}"


def _fallback_mastery(skill_scores: list, dim_scores: list = None) -> str:
    if not skill_scores:
        return "暂无评分数据"
    weak = [s for s in skill_scores if s["score"] < 70]
    good = [s for s in skill_scores if s["score"] >= 85]
    lines = []
    if good:
        lines.append(f"掌握较好的技能：{', '.join(s['skill_name'] for s in good)}")
    if weak:
        lines.append(f"薄弱技能点（需加强）：{', '.join(s['skill_name'] for s in weak)}")
        lines.append("建议：针对薄弱技能点增加实操练习次数，教师可进行专项指导。")
    else:
        lines.append("各技能点掌握均衡，继续保持。")
    return "\n".join(lines)
