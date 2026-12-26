"""兼容公开桥接协议的单任务客户端。固定公开样本，不加载用户工程，不接收任意 URL。"""
from contextlib import contextmanager
import http.client as http
from http.server import BaseHTTPRequestHandler,HTTPServer
import json
from hashlib import sha256
import os
import re
import secrets
import threading
from src.eda.client import check,save,Refusal
from .tasks import authorize,question,QUESTIONS

LOCAL="127.0.0.1"
PORT=8765
PROVIDER="generativelanguage.googleapis.com"
LIMIT=65536


def model_id(value):
    if value=="gemini-3.5-flash-lite":
        return value
    check(isinstance(value,str) and re.fullmatch(r"gemini-[0-9]+(?:\.[0-9]+)?-pro(?:-preview(?:-[0-9-]+)?|-\d{3})?",value),
          "需明确选择 Pro 型号或已接入的 gemini-3.5-flash-lite")
    return value


def encode(obj):
    return json.dumps(obj,ensure_ascii=False,separators=(",",":")).encode("utf8")


def request(conn,method,path,data=None,headers=None):
    try:
        body=None if data is None else encode(data)
        conn.request(method,path,body=body,headers={"Content-Type":"application/json",**(headers or {})})
        reply=conn.getresponse()
        check(reply.status==200,f"接口返回 HTTP {reply.status}，已停止，不重试")
        payload=reply.read(LIMIT+1)
        check(len(payload)<=LIMIT,"接口结果超长")
        result=json.loads(payload)
        check(isinstance(result,dict),"接口格式错误")
        return result
    except (OSError,ValueError,http.HTTPException,RecursionError) as exc:
        # 上游异常可能包含凭据或服务端响应。只报告失败类型。
        raise Refusal("接口不可用 "+type(exc).__name__) from None
    finally:
        conn.close()


def health(port=PORT):
    d=request(http.HTTPConnection(LOCAL,port,timeout=3),"GET","/health")
    check(d.get("status")=="ok" and isinstance(d.get("default_model"),str),"本机服务与接口协议不符")
    return d["default_model"]


def via_bridge(payload,token,port=PORT):
    check(token and token.isascii() and token.isprintable(),"缺少有效的 BRIDGE_API_KEY")
    health(port)
    data=request(http.HTTPConnection(LOCAL,port,timeout=90),"POST","/v1/task",
                 payload,{"Authorization":"Bearer "+token})
    check(data.get("project")==payload["project"] and data.get("model")==payload["model"] and
          isinstance(data.get("result"),str),"桥接回执项目或模型不符")
    return data["result"],{"model_version":None,"usage":None}


def google(payload,key):
    check(key and key.isascii() and key.isprintable(),"尚未配置本机 GEMINI_API_KEY")
    model=model_id(payload["model"])
    body={"contents":[{"role":"user","parts":[{"text":payload["instruction"]}]}],
          "generationConfig":{"responseMimeType":"application/json","maxOutputTokens":2048}}
    data=request(http.HTTPSConnection(PROVIDER,timeout=90),"POST",
                 f"/v1beta/models/{model}:generateContent",body,{"x-goog-api-key":key})
    rows=data.get("candidates")
    check(isinstance(rows,list) and len(rows)==1 and isinstance(rows[0],dict)
          and rows[0].get("finishReason")=="STOP","未取得完整单一候选")
    content=rows[0].get("content")
    parts=content.get("parts") if isinstance(content,dict) else None
    check(isinstance(parts,list) and parts and all(isinstance(v,dict) for v in parts),"接口正文无效")
    text="".join(v["text"] for v in parts if isinstance(v.get("text"),str) and not v.get("thought"))
    version=data.get("modelVersion")
    check(isinstance(version,str) and re.fullmatch(re.escape(model)+r"(?:-[0-9]+)*",version),
          "返回版本与请求的模型不同，不能计为通过")
    usage=data.get("usageMetadata",{})
    check(isinstance(usage,dict),"用量回执无效")
    counts={k:usage[k] for k in ("promptTokenCount","candidatesTokenCount","totalTokenCount")
            if type(usage.get(k)) is int}
    return text,{"model_version":version,"usage":counts or None}


# 即使有人误将自己的工程放进示例目录，也不能把改过的网络名等带入请求。
PUBLIC={
    "M01":"610738660b8962840222e6b7e02221b6e0bf1054274120ab196e21abab77cdc5",
    "M02":"30b9faa001040b56c98c5dd071e648905ce53c34b12649bc14c86e1202df7862",
    "M03":"603ebea9400658fe7ea14b2c8192624386c85c548ff8f836368553ddbc9eb65d",
    "M04":"aec25179b87f32d6fd5dd58123b8fd720f12f8d360bf333ca7eefd6f9d774973",
    "M05":"a14153b8547a181e1e46ffc8c369fde7a6af6713646c078ea8b70ef9983f1dcf",
    "M06":"19c2b4a2904c9f902642f82780997ec351f4bd53f3d11f62af4c3431c048ce0c"
}


def packet(sample,model):
    # 外发允许项只有软件内置的公开题目。没有自由文本、路径或系统指令参数。
    check(sample in PUBLIC,"不是内置的公开题目")
    prompt=question(sample)
    check(sha256(prompt.encode()).hexdigest()==PUBLIC[sample],"题目或样板读数有变，禁止发送")
    return {"project":"PCB-Mentor","model":model_id(model),"instruction":prompt}


def live(sample,model,via,out):
    payload=packet(sample,model)
    if via=="bridge":
        answer,metadata=via_bridge(payload,os.getenv("BRIDGE_API_KEY",""))
    else:
        answer,metadata=google(payload,os.getenv("GEMINI_API_KEY",""))
    clean=authorize(sample,answer)
    result=dict(sample=sample,via=via,requested_model=model,**metadata,
                cost="未知，按本人 Google 用量记录核对",proposal=clean,
                evidence="仅验证模型的范围提案，未写工程")
    save(out/"gemini.json",result)
    save(out/"intent.json",clean)
    return result


def status():
    return {"接口":"本机回环 8765","Google 密钥已配置":bool(os.getenv("GEMINI_API_KEY")),
            "桥接密钥已配置":bool(os.getenv("BRIDGE_API_KEY")),
            "型号变量已设置":bool(os.getenv("GEMINI_MODEL")),"已向模型发送":False}


@contextmanager
def contract_server(token,expected):
    """仅用于协议自测。内存请求原样回显一个固定标识，不模拟模型判定。"""
    class Handler(BaseHTTPRequestHandler):
        timeout=3
        def log_message(self,*args):
            pass
        def send(self,code,obj):
            raw=encode(obj)
            self.send_response(code)
            self.send_header("Content-Type","application/json")
            self.send_header("Content-Length",str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        def do_GET(self):
            if self.path=="/health":
                self.send(200,{"status":"ok","default_model":"contract-test"})
            else:
                self.send(404,{})
        def do_POST(self):
            if self.path!="/v1/task":
                return self.send(404,{})
            try:
                size=int(self.headers.get("Content-Length",0))
            except ValueError:
                return self.send(400,{})
            if not 0<size<16384:
                return self.send(400,{})
            # Windows 上关闭仍有未读正文的套接字可能触发连接重置，丢掉 403。
            # 仅读完有长度和超时限制的回环测试数据，鉴权通过前不解析或处理正文。
            body=self.rfile.read(size)
            if not secrets.compare_digest(self.headers.get("Authorization","").encode(),("Bearer "+token).encode()):
                return self.send(403,{})
            if body!=encode(expected):
                return self.send(400,{})
            self.send(200,dict(project=expected["project"],model=expected["model"],result="contract-ok"))
    with HTTPServer((LOCAL,0),Handler) as server:
        listener=threading.Thread(target=server.serve_forever,kwargs={"poll_interval":.05},daemon=True)
        listener.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            listener.join(3)


def selftest():
    payload=packet("M01","gemini-3.1-pro-preview")
    token=secrets.token_urlsafe(32)
    with contract_server(token,payload) as port:
        answer,_=via_bridge(payload,token,port)
        check(answer=="contract-ok","本机协议回显不符")
        try:
            via_bridge(payload,token+"-invalid",port)
        except Refusal as exc:
            check("403" in str(exc),"错误令牌未按预期拒绝")
        else:
            raise Refusal("未拒绝错误令牌")
    return dict(health=True,task=True,invalid_token_rejected=True,external_calls=0,
                scope="真实本机 HTTP 协议自测，未调用模型，临时端口已关闭")

def register(sub):
    entry=sub.add_parser("gemini",allow_abbrev=False,help="Gemini 公开题目验证，默认不联网")
    entry.add_argument("operation",choices=["status","selftest","verify","replay"],nargs="?",default="status")
    entry.add_argument("--sample",choices=sorted(QUESTIONS),default="M01")
    entry.add_argument("--via",choices=["bridge","google"],default="bridge")
    entry.add_argument("--model",default=os.getenv("GEMINI_MODEL"))
    entry.add_argument("--live",action="store_true",help="本人确认调用可能计费的模型一次，发送固定公开题目")


def command(args,out):
    if args.operation=="verify":
        check(args.live,"接入真实模型可能计费，请由本人明确 --live")
        return live(args.sample,args.model,args.via,out)
    check(not args.live,"--live 只能用于 verify")
    if args.operation=="replay":
        from .batch import replay
        return replay(out)
    result=selftest() if args.operation=="selftest" else status()
    save(out/"gemini.json",result)
    return result
