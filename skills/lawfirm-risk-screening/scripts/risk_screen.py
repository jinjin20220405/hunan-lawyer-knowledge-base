#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""律师事务所风险自动初筛（本地运行，不联网，只用 Python 标准库；读 .xlsx 需要 openpyxl）。

用法：
  全所体检：python risk_screen.py --ledger 案件台账.csv --staff 人员名册.csv --out 报告目录
  新案筛查：python risk_screen.py --ledger 案件台账.csv --staff 人员名册.csv --new 新收案.csv --out 报告目录
  推广检查：python risk_screen.py --accounts 推广账号台账.csv --copy 文案1.txt 文案2.md --out 报告目录
  风险代理上限试算：python risk_screen.py --fee-cap 6000000

脚本只做初筛，不下结论。"红"是依规则文义触碰禁止情形，"黄"是需要披露、同意、补正或裁量，
"提示"是需要留意。没有命中不等于没有风险，报告会列出数据缺口和脚本查不到的事项。
"""
import argparse, csv, datetime as dt, difflib, os, re, sys, unicodedata
from collections import defaultdict

RED, YEL, TIP = "红", "黄", "提示"
ORDER = {RED: 0, YEL: 1, TIP: 2}
LITIG = ("民事", "行政", "仲裁", "执行", "破产")
CASE_COLS = ["案件编号", "业务类型", "案件标识", "法律事务标识", "委托人", "委托人诉讼地位", "委托人关联方",
             "对方当事人", "对方法定代表人或代理人", "承办律师", "案由或事项", "办理机关", "案件性质",
             "共同委托", "委托日期", "终止日期", "书面合同", "利冲审查", "知情同意书", "收费方式", "标的额",
             "律师费", "风险代理专门合同", "收款方式", "代收日期", "入账日期", "已收费", "已开票",
             "重大事项标签", "向律所报告", "向主管机关和律协报告", "归档日期"]
STAFF_COLS = ["姓名", "身份", "近亲属", "近亲属司法机关任职", "原任职机关", "离任日期", "仲裁机构任职"]
ACC_COLS = ["账号名称", "平台", "账号类型", "开通日期", "向律所备案日期", "向律协备案日期", "主页公示完整",
            "公开投诉电话和邮箱", "运营人", "运营人身份", "第三方参与", "第三方书面协议", "内容审核留痕"]

# 依据只写已核验的条文；效力状态见 references/01-法源与效力清单.md
B = {
    "C01": "律师法第42条、第51条第3项、第54条第5项；处分规则第20条第1、5项；执业行为规范第51条第1、5项；湘司发〔2012〕67号第8条第1、7项",
    "C02": "处分规则第20条第7项；执业行为规范第51条第7项；湘司发〔2012〕67号第8条第9项",
    "C03": "处分规则第20条第6项；执业行为规范第51条第6项；湘司发〔2012〕67号第8条第8项",
    "C04": "处分规则第20条第4项；执业行为规范第51条第4项；湘司发〔2012〕67号第8条第5项",
    "C05": "律师执业管理办法第28条；刑诉法解释第43条；律师办理刑事案件规范第13条第1款",
    "C06": "律师办理刑事案件规范第13条第2款；湘司发〔2012〕67号第9条第3项、第8条第6项",
    "C07": "处分规则第20条第8项；处罚办法第7条第3项；湘司发〔2012〕67号第8条第3项",
    "C08": "处分规则第21条第5项（限同一法律事务）；湘司发〔2012〕67号第12条",
    "C09": "处分规则第21条第3、4项；执业行为规范第52条第3、4项；湘司发〔2012〕67号第9条第4、5项",
    "C10": "处分规则第21条第5项；执业行为规范第52条第5项；湘司发〔2012〕67号第9条第6项",
    "C11": "律师法第41条；湘司发〔2012〕67号第12条",
    "C12": "无直接禁止条文；参照处分规则第21条第6项兜底、references/05 判例一",
    "C13": "律师法第42条；处分规则第20条第1、2、5项",
    "C14": "处分规则第21条第1、2项；执业行为规范第52条第1、2项；湘司发〔2012〕67号第9条第1、2项",
    "C15": "律师法第44条第1款、第51条第4项；处分规则第20条第9项；司发通〔2021〕61号第3条",
    "C16": "律师执业管理办法第28条第2款；司发通〔2021〕61号第3条",
    "C17": "司发通〔2021〕61号第4条第2项、第10条；律师法第44条第2款",
    "C18": "律师执业管理办法第28条第3款；处分规则第20条第10项",
    "C19": "处罚办法第7条第5项；律师执业管理办法第28条第3款",
    "C20": "重大事项报告规则第7条第3项；法官法第24条；检察官法第25条",
    "C21": "处分规则第21条第6项兜底；执业行为规范第52条第6项",
    "P01": "律师法第28条；处分规则第27条第1项",
    "P02": "司发通〔2021〕87号第（九）项；律师法第43条第1项；处分规则第27条第3项",
    "P03": "司发通〔2021〕87号第（四）项",
    "P04": "司发通〔2021〕87号第（六）项；处分规则第27条第6项",
    "P05": "司发通〔2021〕87号第（七）项；湘司发〔2014〕3号第21条、第26条",
    "P06": "重大事项报告规则第5条、第6条、第15条",
    "P07": "重大事项报告规则第8条、第9条、第11条；湘司发〔2014〕3号第23条",
    "P08": "律师法第26条；律师事务所管理办法第46条；湘司发〔2014〕3号第73条",
    "P09": "处分规则第27条第5项；湘司发〔2014〕3号第24条",
    "P10": "湘司发〔2014〕3号第64条",
    "P11": "律师执业管理办法第31条第2款",
    "A01": "长沙指引第5条（仅长沙）", "A02": "长沙指引第6条（仅长沙）；省网推规定第5条",
    "A03": "省网推规定第5条；长沙指引第5条、第6条", "A04": "省网推规定第6条；长沙指引第4条",
    "A05": "省网推规定第8条；长沙指引第8条", "A06": "省网推规定第17条；长沙指引第21条",
    "A07": "省网推规定第7条；长沙指引第4条、第9条", "A08": "省网推规定第5条；长沙指引第22条",
    "T01": "省网推规定第11条第1项；长沙指引第14条", "T02": "省网推规定第11条第2项；长沙指引第12条",
    "T03": "省网推规定第11条第3项；长沙指引第14条；处分规则第29条第2项", "T04": "省网推规定第12条；长沙指引第11条",
    "T05": "省网推规定第10条第3项；长沙指引第16条", "T06": "省网推规定第10条第4项；长沙指引第17条",
    "T07": "省网推规定第11条第5项",
}

BAN_CONTINGENT = ["刑事", "行政诉讼", "国家赔偿", "群体性", "婚姻", "继承", "社会保险待遇", "最低生活保障", "赡养费",
                  "抚养费", "扶养费", "抚恤金", "救济金", "工伤", "劳动报酬"]
REPORT_EXT = ["集团犯罪", "涉黑", "领导干部", "外国人", "台湾", "重大社会影响", "群体性", "国家重点工程", "政府",
              "公共利益", "死刑", "无罪辩护", "督办", "涉台", "涉外"]


def nfkc(s):
    return unicodedata.normalize("NFKC", str(s or "")).strip()


def norm(s):
    return re.sub(r"[\s·•・.,，。\-—_()（）\[\]【】\"'“”]", "", nfkc(s)).lower()


def core(s):
    s = norm(s)
    s = re.sub(r"(股份有限公司|有限责任公司|有限公司|集团公司|分公司|公司|集团|支行|分行|银行股份)$", "", s)
    return s


def split(s):
    return [x.strip() for x in re.split(r"[;；、\n|]", nfkc(s)) if x.strip()]


def is_org(s):
    return bool(re.search(r"(公司|银行|集团|厂|店|中心|医院|学校|学院|委员会|合作社|政府|局|所|社|会|企业|部|行)$", nfkc(s)))


def same(a, b):
    """返回 'same' / 'like' / None。like 只用于机构名称，自然人只认全名。"""
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return None
    if na == nb:
        return "same"
    if is_org(a) and is_org(b):
        ca, cb = core(a), core(b)
        if min(len(ca), len(cb)) >= 4 and (ca in cb or cb in ca or difflib.SequenceMatcher(None, ca, cb).ratio() >= 0.9):
            return "like"
    return None


def hit(xs, ys):
    best = None
    for x in xs:
        for y in ys:
            r = same(x, y)
            if r == "same":
                return (x, y, "same")
            if r and not best:
                best = (x, y, r)
    return best


def pdate(s):
    s = nfkc(s)
    if not s:
        return None
    m = re.match(r"(\d{4})\D+(\d{1,2})\D+(\d{1,2})", s) or re.match(r"^(\d{4})(\d{2})(\d{2})$", s)
    if not m:
        return None
    try:
        return dt.date(*map(int, m.groups()))
    except ValueError:
        return None


def money(s):
    """解析金额，支持"万""亿"。无法解析返回 None。"""
    s = nfkc(s).replace(",", "").replace("元", "").replace("人民币", "").replace("¥", "").strip()
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(万|亿)?", s)
    if not m:
        return None
    return float(m.group(1)) * {"万": 1e4, "亿": 1e8, None: 1}[m.group(2)]


def yes(s):
    return nfkc(s) in ("是", "有", "Y", "y", "yes", "已", "√", "1", "已完成", "已报告", "已签")


def no(s):
    return nfkc(s) in ("否", "无", "N", "n", "no", "未", "×", "0", "未完成", "未报告", "未签")


def add_years(d, n):
    try:
        return d.replace(year=d.year + n)
    except ValueError:
        return d.replace(year=d.year + n, day=28)


def workdays(a, b):
    """a 次日起到 b（含）的工作日数。只扣周末，不扣法定节假日，也不加调休上班日。"""
    n, d = 0, a
    while d < b:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return n


def fee_cap(x):
    """司发通〔2021〕87号第（六）项，分段累计。"""
    cap, lo = 0.0, 0.0
    for hi, r in ((1e6, .18), (5e6, .15), (1e7, .12), (5e7, .09), (float("inf"), .06)):
        if x > lo:
            cap += (min(x, hi) - lo) * r
        lo = hi
    return cap


def read_table(path, cols, gaps):
    if not path:
        return []
    if path.lower().endswith((".xlsx", ".xlsm")):
        try:
            import openpyxl
        except ImportError:
            sys.exit("读取 Excel 需要 openpyxl，请先安装，或把表另存为 CSV（UTF-8）。")
        ws = openpyxl.load_workbook(path, read_only=True, data_only=True).active
        rows = [[("" if c is None else (c.strftime("%Y-%m-%d") if hasattr(c, "strftime") else str(c))) for c in r]
                for r in ws.iter_rows(values_only=True)]
    else:
        raw = open(path, "rb").read()
        for enc in ("utf-8-sig", "gb18030"):
            try:
                txt = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        else:
            sys.exit(f"无法识别文件编码：{path}")
        rows = list(csv.reader(txt.splitlines()))
    rows = [r for r in rows if any(nfkc(c) for c in r)]
    if not rows:
        gaps.append(f"《{os.path.basename(path)}》是空表")
        return []
    head = [nfkc(h) for h in rows[0]]
    miss = [c for c in cols if c not in head]
    if miss:
        gaps.append(f"《{os.path.basename(path)}》缺少列：{'、'.join(miss)}。相关检查未执行")
    out = []
    for i, r in enumerate(rows[1:], 2):
        d = {c: "" for c in cols}
        d.update({h: nfkc(v) for h, v in zip(head, r)})
        d["_row"] = i
        out.append(d)
    return out


class Report:
    def __init__(self):
        self.items, self.seen, self.gaps = [], set(), []

    def add(self, code, lvl, who, what, todo, basis=None):
        k = (code, tuple(sorted(who)), what)
        if k in self.seen:
            return
        self.seen.add(k)
        self.items.append(dict(code=code, lvl=lvl, who=list(who), what=what, todo=todo, basis=basis or B[code]))


def cid(c):
    return c["案件编号"] or f"第{c['_row']}行"


def active(c, on):
    e = pdate(c["终止日期"])
    return e is None or e > on


def is_crim(c):
    return "刑事" in c["业务类型"]


def is_gw(c):
    return "顾问" in c["业务类型"]


def is_lit(c):
    return any(k in c["业务类型"] for k in LITIG)


def tag(m):
    return "" if m[2] == "same" else f"（名称相近：“{m[0]}”与“{m[1]}”，先核对是否同一主体）"


def pair_check(n, o, rep, today):
    """n 是后建立的委托，o 是先建立的委托。"""
    on = pdate(n["委托日期"]) or today
    who = [cid(n), cid(o)]
    nl, ol = set(map(norm, split(n["承办律师"]))), set(map(norm, split(o["承办律师"])))
    samelaw = bool(nl & ol)
    nc = split(n["委托人"]) + split(n["委托人关联方"])
    oc = split(o["委托人"]) + split(o["委托人关联方"])
    no_, oo = split(n["对方当事人"]), split(o["对方当事人"])
    samecase = bool(norm(n["案件标识"])) and norm(n["案件标识"]) == norm(o["案件标识"])
    samemat = samecase or (bool(norm(n["法律事务标识"])) and norm(n["法律事务标识"]) == norm(o["法律事务标识"]))
    oact = active(o, on)
    oend = pdate(o["终止日期"])
    within1 = (not oact) and oend and on <= add_years(oend, 1)

    # 刑事同案
    if samecase and is_crim(n) and is_crim(o):
        roles = (n["委托人诉讼地位"], o["委托人诉讼地位"])
        vic = ["被害" in r or "自诉" in r or "附带民事诉讼原告" in r for r in roles]
        deft = [any(k in r for k in ("嫌疑", "被告")) and "附带民事诉讼原告" not in r for r in roles]
        if (vic[0] and deft[1]) or (vic[1] and deft[0]):
            rep.add("C04", RED, who, "同一刑事案件中，本所既代理被害人又为嫌疑人或被告人辩护",
                    "停止建立后一委托。只有县区域内仅一家律所且事先取得同意（省规定要求书面）时才有例外，由管理者核实")
            return
        if deft[0] and deft[1] and not hit(split(n["委托人"]), split(o["委托人"])):
            if samelaw:
                rep.add("C05", RED, who, "同一律师为两名以上同案嫌疑人或被告人辩护", "更换承办律师或不接受后一委托；更换后仍要按 C06 取得同意")
            else:
                ok = yes(n["知情同意书"]) and yes(o["知情同意书"])
                rep.add("C06", TIP if ok else YEL, who, "同所不同律师为同案嫌疑人、被告人分别辩护",
                        "核对双方同意书是否写明冲突事实和不利后果，并设信息隔离" if ok else
                        "向双方委托人告知并取得书面同意，设信息隔离；另查是否由律师“邀集、约定、安排”分别辩护，属此情形的，省规定第8条第6项列为禁止")
            return
    # 刑事关联案：同一律师为不同案但事项关联的人辩护
    if is_crim(n) and is_crim(o) and samemat and not samecase and samelaw and not hit(split(n["委托人"]), split(o["委托人"])):
        rep.add("C05", RED, who, "同一律师为未同案处理但犯罪事实关联的嫌疑人、被告人辩护", "更换承办律师或不接受后一委托")
        return

    # 对立方向：新委托的对方 = 旧委托的委托人；或新委托人 = 旧委托的对方
    m1 = hit(no_, oc)
    m2 = hit(nc, oo)
    m = m1 or m2
    if not m:
        if samecase and is_lit(n) and not hit(split(n["委托人"]), split(o["委托人"])):
            rep.add("C21", TIP, who, "同一案件中为同侧两名以上委托人代理", "核对各委托人之间有无追偿、责任分担或互相推责；有的，按 C09 告知并取得书面同意，对立明显的不接受")
        # 多债权人对同一债务人
        k = hit(no_, oo)
        dist = lambda c: any(w in c["业务类型"] + c["案件性质"] + c["案由或事项"] for w in ("执行", "破产", "清偿"))
        if k and k[2] == "same" and oact and (dist(n) or dist(o)) and not hit(nc, oc):
            rep.add("C12", YEL, who, f"本所同时代理两名以上债权人向同一债务人“{k[0]}”主张权利，且涉及执行或破产分配",
                    "判断财产是否不足、受偿是否此消彼长；是的，向各委托人披露并取得书面同意，财产线索不得互用")
        return
    t = tag(m)
    if samecase and (is_lit(n) or is_lit(o)):
        if oact:
            rep.add("C01", RED, who, f"同一案件中本所为对立双方提供代理{t}" + ("，且承办律师相同" if samelaw else ""),
                    "不接受后一委托；已签约的，按先委托优先原则终止后一委托，并处理退费和资料返还")
        else:
            rep.add("C02", RED, who, f"前一委托已终止，本所在同一案件的后续程序中转而代理对方{t}", "不接受后一委托。取得同意也不能豁免")
        return
    if samemat and not (is_lit(n) or is_lit(o) or is_crim(n) or is_crim(o)):
        if oact:
            if yes(n["共同委托"]) and yes(o["共同委托"]):
                rep.add("C03", TIP, who, f"同一非诉事务中为有利害关系的各方服务，登记为共同委托{t}", "核对各方共同委托的书面文件是否齐全")
            else:
                rep.add("C03", RED, who, f"同一非诉事务中，本所同时代理有利害关系的各方{t}", "除非各方共同委托，否则不接受后一委托")
            return
    if m1 and is_gw(o) and oact:
        rep.add("C07", RED, who, f"对方当事人“{m[0]}”是本所在任顾问单位{t}",
                "不接受。同所其他律师代理是否可走处分规则第21条第4项的同意路径，条文之间有解释空间，由管理者定；拿不准的，报司法行政机关或律师协会")
        return
    if m2 and is_gw(n) and oact:
        rep.add("C07", RED, who, f"拟建立顾问关系的单位“{m[0]}”是本所在办事项的对方当事人{t}",
                "先处理在办案件的冲突再谈顾问合同：签约后继续代理原案，即落入处分规则第20条第8项。未经在办案件委托人同意而签顾问合同，有判例认定合同无效并判律所退费（references/05 判例二）")
        return
    if m1 and is_gw(o) and within1 and not samemat:
        rep.add("C08", YEL, who, f"顾问合同终止不满一年，本所代理他人对抗原顾问单位“{m[0]}”{t}",
                "先查是否与顾问期间处理过的事务相同：相同的，须取得原顾问单位同意；不同的，现行条文没有一概禁止，但保密义务不因终止而消灭，由管理者裁量")
        return
    if oact:
        d = "在办委托人是新案的对方当事人" if m1 else "新委托人是在办案件的对方当事人"
        ok = yes(n["知情同意书"])
        rep.add("C09", TIP if ok else YEL, who, f"{d}：“{m[0]}”{t}",
                "核对同意书是否覆盖双方、是否写明冲突事实和不利后果" if ok else "向双方委托人告知冲突事实和不利后果，取得书面知情同意；任何一方不同意的，不接受后一委托")
        return
    if samemat and within1:
        rep.add("C10", YEL, who, f"前一委托终止不满一年，就同一法律事务接受对方委托{t}", "取得原委托人书面同意；如果其实是同一案件的后续程序，改按 C02 处理，不得接受")
        return
    if m1:
        rep.add("C11", TIP, who, f"原委托人“{m[0]}”现在是对方当事人{t}", "不得使用原委托中获得的对其不利的信息；承办律师相同的，建议换人")


def fams(s):
    """近亲属列格式：姓名(关系)；姓名(关系)"""
    return [re.sub(r"[(（].*?[)）]", "", x).strip() for x in split(s)]


def staff_check(c, staff, rep, today):
    on = pdate(c["委托日期"]) or today
    lawyers = set(map(norm, split(c["承办律师"])))
    opp, reps = split(c["对方当事人"]), split(c["对方法定代表人或代理人"])
    organ = split(c["办理机关"])
    litig = is_lit(c) or is_crim(c)
    for s in staff:
        me = norm(s["姓名"]) in lawyers
        w = [cid(c)]
        if s["姓名"] and hit(opp, [s["姓名"]]):
            rep.add("C13", RED, w, f"对方当事人与本所人员“{s['姓名']}”同名", "核对是否本人。是本人的，本所其他律师不得代理其对方")
        for f in fams(s["近亲属"]):
            if hit(opp, [f]):
                if me:
                    rep.add("C13", RED, w, f"承办律师“{s['姓名']}”的近亲属“{f}”与对方当事人同名", "核对身份。属实的，承办律师回避；换人后仍按 C14 取得同意")
                else:
                    rep.add("C14", YEL, w, f"本所“{s['姓名']}”的近亲属“{f}”与对方当事人同名", "核对身份。属实的，告知委托人并取得书面同意")
            if hit(reps, [f]):
                if me:
                    rep.add("C13", RED, w, f"承办律师“{s['姓名']}”的近亲属“{f}”是对方法定代表人或代理人", "核对身份。属实的，承办律师不得办理")
                else:
                    rep.add("C14", YEL, w, f"本所“{s['姓名']}”的近亲属“{f}”是对方法定代表人或代理人", "核对身份。省规定第9条第1项把对方法定代表人的近亲属也列入，须书面同意")
        old, left = split(s["原任职机关"]), pdate(s["离任日期"])
        if me and old and litig and any(k in "".join(old) for k in ("法院", "检察院")):
            if left and on < add_years(left, 2):
                rep.add("C15", RED, w, f"承办律师“{s['姓名']}”从{'、'.join(old)}离任不满二年即担任诉讼代理人或辩护人", "更换承办律师，且不得以其他方式参与办案")
            elif not left:
                rep.gaps.append(f"人员名册：{s['姓名']}登记了原任职机关但没有离任日期，二年限制未能判断")
            if hit(organ, old):
                rep.add("C16", RED, w, f"承办律师“{s['姓名']}”在原任职机关“{hit(organ, old)[0]}”办理的案件中担任代理人或辩护人", "更换承办律师。此项没有期限。例外限于作为当事人的监护人或近亲属")
        if "仲裁" in c["业务类型"] and split(s["仲裁机构任职"]):
            h = hit(organ, split(s["仲裁机构任职"]))
            if h:
                if me:
                    rep.add("C19", RED, w, f"承办律师“{s['姓名']}”在本人任职的仲裁机构“{h[0]}”代理案件",
                            "处罚办法（2010）文义上禁止；执业管理办法（2016）只禁止承办与本人办理过的案件有利益冲突的事务。两者口径不一，由管理者从严掌握或请示主管机关")
                else:
                    rep.add("C18", YEL, w, f"本所“{s['姓名']}”是受理机构“{h[0]}”的仲裁员", "确认其是否为本案仲裁员。是的，本所律师不得代理；组庭后再核一次")
        if organ and split(s["近亲属司法机关任职"]):
            h = hit(organ, [re.sub(r"^.*?[:：]", "", x) for x in split(s["近亲属司法机关任职"])])
            if h:
                rep.add("C20", YEL if me else TIP, w, f"本所“{s['姓名']}”的近亲属在办理机关“{h[0]}”任职", "核对关系和岗位，确认已向律所报告；承办律师属此情形的，建议换人并提示回避")


def single_check(c, rep, today, new=False):
    w = [cid(c)]
    act = active(c, today)
    allt = c["业务类型"] + c["案件性质"] + c["案由或事项"]
    if is_lit(c) and len(split(c["委托人"])) > 1:
        rep.add("C21", TIP, w, f"一案代理{len(split(c['委托人']))}名委托人", "核对各委托人之间有无追偿、责任分担或互相推责；有的，告知并取得书面同意，对立明显的不接受")
    if no(c["书面合同"]):
        rep.add("P01", RED, w, "没有书面委托合同", "补签前不得继续办理；查明是否私自收案")
    if not new and act and not yes(c["利冲审查"]):
        rep.add("P08", YEL, w, "没有利益冲突审查记录", "补做审查并留痕")
    pay = c["收款方式"]
    if pay and not re.search(r"对公|公户|律所账户|基本户|财务", pay):
        if "代收" in pay:
            a, b = pdate(c["代收日期"]), pdate(c["入账日期"])
            if not a:
                rep.add("P02", YEL, w, "律师代收律师费，没有代收日期", "补登日期，核对是否属于交通不便等特殊情况、是否由当事人提出")
            elif not b:
                n = workdays(a, today)
                rep.add("P02", RED if n > 3 else YEL, w, f"律师代收律师费，已过{n}个工作日未登记入账", "立即转入律所账户；代收期限是3个工作日")
            elif workdays(a, b) > 3:
                rep.add("P02", RED, w, f"律师代收后{workdays(a, b)}个工作日才入账，超过3个工作日", "查明原因并留痕；扣除法定节假日后重新核算")
            else:
                rep.add("P02", TIP, w, "律师代收律师费，已在期限内入账", "核对是否属于交通不便等特殊情况、是否由当事人提出")
        else:
            rep.add("P02", RED, w, f"律师费收款方式登记为“{pay}”，不是律所账户", "查明是否私自收费；立即转入律所账户并补开票据")
    if yes(c["已收费"]) and no(c["已开票"]):
        rep.add("P09", YEL, w, "已收费未开票", "补开合法票据，不得以内部收据代替")
    if "风险" in c["收费方式"]:
        ban = [k for k in BAN_CONTINGENT if k in allt]
        if c["业务类型"].startswith("行政") and "行政诉讼" not in ban:
            ban.append("行政诉讼")
        if ban:
            rep.add("P03", RED, w, f"对禁止风险代理的案件约定风险代理（{'、'.join(ban)}）", "改为固定或计时收费；已签的，协商变更并清退违规部分")
        amt, fee = money(c["标的额"]), money(c["律师费"])
        if amt is not None and fee is not None:
            cap = fee_cap(amt)
            if fee > cap + 0.005:
                rep.add("P04", RED, w, f"风险代理费{fee:,.2f}元，超过上限{cap:,.2f}元（按登记标的额{amt:,.2f}元分段计算）",
                        "下调收费。规定的计费基数是当事人最终实现的债权或减免的债务金额，结案时要按实际数额重算；各环节收费合并计算")
        else:
            rep.gaps.append(f"{cid(c)}：风险代理缺少可计算的标的额或律师费，上限未核")
        if not yes(c["风险代理专门合同"]):
            rep.add("P05", YEL, w, "没有登记专门的书面风险代理合同和告知内容", "补签专门合同，以醒目方式告知含义、禁止范围、最高限额；并核对主任同意和合伙人会议审查记录")
    tags = [k for k in REPORT_EXT if k in c["重大事项标签"] + c["案件性质"]]
    amt = money(c["标的额"])
    if amt and amt > 5e7 and not is_crim(c) and not is_gw(c):
        tags.append("争议标的超过五千万元")
    if tags and (act or new):
        if not yes(c["向律所报告"]):
            rep.add("P06", YEL, w, f"可能属于重大事项（{'、'.join(tags)}），没有向律所报告的记录", "承办律师向律所报告；律所登记")
        if not yes(c["向主管机关和律协报告"]):
            rep.add("P07", YEL, w, f"可能属于重大事项（{'、'.join(tags)}），没有向主管司法行政机关和律师协会报告的记录",
                    "3个工作日内书面报告。报告规则第8、9条的范围窄于湘司发〔2014〕3号第23条，后者要求第5、6条所列案件都报；从严的话一并报告")
    e = pdate(c["终止日期"])
    if e and e < today - dt.timedelta(days=92) and not c["归档日期"]:
        rep.add("P10", TIP, w, "结案超过三个月没有归档日期", "督促承办律师归档")
    if new and is_crim(c) and any(k in c["委托人诉讼地位"] for k in ("嫌疑", "被告")):
        rep.add("P11", TIP, w, "新收刑事辩护案件", "接受委托后三日内向办案机关提交接受委托告知函")


def staff_only(staff, rep, today):
    for s in staff:
        left, old = pdate(s["离任日期"]), "".join(split(s["原任职机关"]))
        if left and any(k in old for k in ("法院", "检察院")) and today < add_years(left, 3):
            rep.add("C17", YEL, [s["姓名"]], f"“{s['姓名']}”从{old}离任不满三年",
                    "核对离任时的职级和原任职机关管辖地区：领导班子成员和相应高级职级人员三年内、其他人员二年内，不得到原任职机关管辖地区内的律所工作")


LINT = [("T01", RED, r"胜诉率|无罪率|包赢|包胜|稳赢|必胜|保底|(?:100|百分(?:之)?百|100\s*%)\s*%?\s*(?:胜|赢|成功|回款|追回)|100%回款|百分百|全胜|不成功不收费|保证(?:胜诉|无罪|缓刑|取保)"),
        ("T01", YEL, r"胜诉|无罪|缓刑"),
        ("T02", YEL, r"最好|最专业|最佳|最强|最权威|唯一|首选|顶级|顶尖|第一(?!条|款|项|审|百|章|节|种|步|次|时间|个|人民|被告|原告|季度|批)|TOP\s*1|NO\.?\s*1"),
        ("T03", RED, r"(?:法院|检察院|公安|法官|检察官|仲裁委?|政府|司法局)[^。；\n]{0,8}(?:关系|人脉|渠道|熟人|内部|资源)|前(?:任)?(?:法官|检察官)[^。；\n]{0,10}(?:亲办|关系|资源)"),
        ("T05", RED, r"\b\d{17}[\dXx]\b|(?<!\d)1[3-9]\d{9}(?!\d)"),
        ("T06", YEL, r"带货|下单|购物车|代言|优惠价|团购"),
        ("T07", YEL, r"(?:挽回|追回|获赔|赔偿|减损)[^。；\n]{0,8}\d[\d,.]*\s*(?:万|亿|元)")]
ADVICE = {"T01": "删除承诺结果和胜诉率、无罪率类表述；单纯叙述程序结果的，人工判断", "T02": "删除绝对化用语；属于有时间地域限定的首案事实或政府认定信息的，保留依据",
          "T03": "删除", "T05": "核对是否当事人信息。是律所对外公示电话的可保留", "T06": "确认不是推销商品或非法律服务", "T07": "核对来源、授权和是否夸大"}


def lint(path, rep):
    name = os.path.basename(path)
    txt = nfkc(open(path, encoding="utf-8-sig", errors="replace").read())
    used = []
    for code, lvl, pat in LINT:
        for m in re.finditer(pat, txt, re.I):
            if any(a <= m.start() < b for a, b in used):
                continue
            used.append(m.span())
            ctx = txt[max(0, m.start() - 12):m.end() + 12].replace("\n", " ")
            rep.add(code, lvl, [name], f"出现“{m.group(0)}”：…{ctx}…", ADVICE[code])
    if not re.search(r"AI\s*生成|含人工智能合成内容|人工智能生成", txt, re.I):
        rep.add("T04", TIP, [name], "没有 AI 生成标识", "用了 AI 的，显著位置标注；长沙指引写明的字样是“AI生成内容”。没用 AI 的忽略本条")


def accounts(rows, rep, today):
    for a in rows:
        w = [a["账号名称"] or f"第{a['_row']}行"]
        op, firm, bar = pdate(a["开通日期"]), pdate(a["向律所备案日期"]), pdate(a["向律协备案日期"])
        isfirm = "所" in a["账号类型"]
        if isfirm:
            if not bar:
                n = workdays(op, today) if op else None
                over = n is None or n > 15
                rep.add("A01", RED if over else YEL, w, "律所账号没有向市律协备案" + (f"，开通已{n}个工作日" if n is not None else "，且没有开通日期"),
                        "15个工作日内备案；未备案不得用于推广，超期的先停用再补办")
            elif op and workdays(op, bar) > 15:
                rep.add("A01", YEL, w, f"律所账号开通{workdays(op, bar)}个工作日后才备案，超过15个工作日", "留存说明；扣除法定节假日后重新核算")
        else:
            if not firm:
                rep.add("A03", RED, w, "律师或团队账号没有向律所备案", "未备案不得用于推广，先停用再补办（长沙为开通后5个工作日内）")
            elif op and workdays(op, firm) > 5:
                rep.add("A02", YEL, w, f"开通{workdays(op, firm)}个工作日后才向律所备案，超过5个工作日", "留存说明；扣除法定节假日后重新核算")
            if firm and not bar:
                rep.add("A02", TIP, w, "台账没有登记报送市律协的日期", "律所在每季度末前把备案台账报市律协")
        if not yes(a["主页公示完整"]):
            rep.add("A04", YEL, w, "主页公示不完整或没有登记", "律所账号：名称、执业许可证号、住所、电话、所属律协；律师账号：姓名、执业证号、律所名称；兼职律师要标注")
        if not yes(a["公开投诉电话和邮箱"]):
            rep.add("A06", YEL, w, "没有公开客户投诉电话和邮箱", "在主页补充")
        if re.search(r"第三方|公司|外包|MCN", a["运营人身份"], re.I):
            rep.add("A07", RED, w, f"账号由第三方运营（{a['运营人']}）", "省规定允许签约后做技术支持、内容编辑，长沙指引禁止交由第三方运营；长沙的律所收回运营权")
        elif re.search(r"实习|助理|行政|非律师", a["运营人身份"]):
            rep.add("A07", YEL, w, f"账号由非律师人员运营（{a['运营人']}，{a['运营人身份']}）", "非律师人员不得独立运营，只能做剪辑、文字整理；改由律师负责")
        if yes(a["第三方参与"]) and not yes(a["第三方书面协议"]):
            rep.add("A05", RED, w, "有第三方参与但没有书面协议", "补签协议，写明禁止冒充律师、承诺结果、私自收费、泄露隐私；查有没有按案源付费")
        if not yes(a["内容审核留痕"]):
            rep.add("A08", YEL, w, "没有内容审核记录", "发布前审核并留存；长沙要求档案保存不少于三年")


def esc(s):
    return str(s).replace("|", "／").replace("\n", " ")


def write(rep, args, today, counts):
    rep.items.sort(key=lambda x: (ORDER[x["lvl"]], x["code"], x["who"]))
    n = {l: sum(i["lvl"] == l for i in rep.items) for l in ORDER}
    L = ["# 律师事务所风险初筛报告", "",
         f"- 筛查日期：{today.year}年{today.month}月{today.day}日", f"- 筛查范围：{counts}",
         f"- 结果：红 {n[RED]} 项，黄 {n[YEL]} 项，提示 {n[TIP]} 项",
         "- 性质：机器初筛，**待管理者确认**。红、黄是筛查分级，不是违规认定", ""]
    for l, t in ((RED, "一、红：先停，管理者当天处理"), (YEL, "二、黄：披露、同意、补正或裁量"), (TIP, "三、提示：留意即可")):
        L += [f"## {t}（{n[l]} 项）", ""]
        rows = [i for i in rep.items if i["lvl"] == l]
        if not rows:
            L += ["无命中。", ""]
            continue
        L += ["| 序号 | 代码 | 对象 | 发现 | 建议处理 | 依据 | 管理者决定 |", "|---|---|---|---|---|---|---|"]
        for k, i in enumerate(rows, 1):
            L.append(f"| {k} | {i['code']} | {esc('、'.join(i['who']))} | {esc(i['what'])} | {esc(i['todo'])} | {esc(i['basis'])} |  |")
        L.append("")
    L += ["## 四、数据缺口（这些地方没有查，不代表没问题）", ""]
    L += [f"- {g}" for g in dict.fromkeys(rep.gaps)] or ["- 未发现表头或关键字段缺失"]
    L += ["", "## 五、脚本查不到、需要人工确认的事项", "",
          "- 委托人和对方的实际控制人、关联公司（表里没填“委托人关联方”的，查不出隐名关联）",
          "- 同名自然人是否同一人；律师近亲属是否申报完整",
          "- 律师曾以法官、检察官、行政机关工作人员、仲裁员身份亲自处理过的案件",
          "- 是否向法律咨询服务机构支付案源费、共用场所、互相持股（references/03 第五节）",
          "- 工作日计算只扣周末，没有扣法定节假日和调休", ""]
    os.makedirs(args.out, exist_ok=True)
    md, cv = os.path.join(args.out, "风险初筛报告.md"), os.path.join(args.out, "风险初筛明细.csv")
    open(md, "w", encoding="utf-8").write("\n".join(L))
    with open(cv, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["级别", "代码", "对象", "发现", "建议处理", "依据", "管理者决定", "处理人", "完成日期"])
        for i in rep.items:
            w.writerow([i["lvl"], i["code"], "、".join(i["who"]), i["what"], i["todo"], i["basis"], "", "", ""])
    print(f"红 {n[RED]}，黄 {n[YEL]}，提示 {n[TIP]}；数据缺口 {len(set(rep.gaps))} 条\n报告：{md}\n明细：{cv}")


def main():
    p = argparse.ArgumentParser(description="律师事务所风险自动初筛")
    p.add_argument("--ledger"); p.add_argument("--staff"); p.add_argument("--new"); p.add_argument("--accounts")
    p.add_argument("--copy", nargs="*", default=[]); p.add_argument("--out", default="筛查结果")
    p.add_argument("--today", help="YYYY-MM-DD，默认当天"); p.add_argument("--fee-cap", type=float)
    a = p.parse_args()
    if a.fee_cap is not None:
        print(f"标的额 {a.fee_cap:,.2f} 元，风险代理各环节合计收费上限 {fee_cap(a.fee_cap):,.2f} 元（司发通〔2021〕87号第（六）项，分段累计）")
        return
    if not any((a.ledger, a.new, a.accounts, a.copy)):
        p.error("至少提供 --ledger、--new、--accounts、--copy 之一")
    today = pdate(a.today) if a.today else dt.date.today()
    if today is None:
        p.error("--today 格式应为 YYYY-MM-DD")
    rep = Report()
    old, new = read_table(a.ledger, CASE_COLS, rep.gaps), read_table(a.new, CASE_COLS, rep.gaps)
    staff = read_table(a.staff, STAFF_COLS, rep.gaps)
    if (old or new) and not staff:
        rep.gaps.append("没有提供人员名册：近亲属、离任法官检察官、仲裁员相关冲突全部未查")
    if new and not old:
        rep.gaps.append("没有提供案件台账：新案只做了单案检查，没有做利益冲突比对")
    for c in old + new:
        for col in ("委托人", "承办律师", "委托日期"):
            if not c[col]:
                rep.gaps.append(f"{cid(c)}：缺少{col}")
        if not is_gw(c) and not c["对方当事人"] and not (is_crim(c) and "被害" not in c["委托人诉讼地位"]):
            rep.gaps.append(f"{cid(c)}：缺少对方当事人，冲突比对不完整")
        for col in ("委托日期", "终止日期", "代收日期", "入账日期"):
            if c[col] and not pdate(c[col]):
                rep.gaps.append(f"{cid(c)}：{col}“{c[col]}”无法识别")
    key = lambda c: pdate(c["委托日期"]) or dt.date.min
    if new:
        for i, n in enumerate(new):
            for o in old:
                pair_check(n, o, rep, today)
            for o in new[:i]:
                pair_check(n, o, rep, today)
        target = new
    else:
        s = sorted(old, key=key)
        for i, n in enumerate(s):
            for o in s[:i]:
                pair_check(n, o, rep, today)
        target = old
    for c in target:
        staff_check(c, staff, rep, today)
        single_check(c, rep, today, new=bool(new))
    if not new:
        staff_only(staff, rep, today)
    acc = read_table(a.accounts, ACC_COLS, rep.gaps)
    accounts(acc, rep, today)
    for f in a.copy:
        lint(f, rep)
    counts = "，".join(x for x in (f"台账 {len(old)} 件" if a.ledger else "", f"新收案 {len(new)} 件" if a.new else "",
                                   f"人员 {len(staff)} 名" if a.staff else "", f"推广账号 {len(acc)} 个" if a.accounts else "",
                                   f"推广文案 {len(a.copy)} 份" if a.copy else "") if x)
    write(rep, a, today, counts)


if __name__ == "__main__":
    main()
