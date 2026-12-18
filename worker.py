"""Heavy PDF work runs in an independent process with a private temporary directory."""
import json,sys,os,subprocess
from pathlib import Path
from engine import f,ocr,save

def model(task,text):
    proc=subprocess.run([str(Path(__file__).with_name('assist'))],input=task+'\n文档原文如下\n'+text,text=True,capture_output=True,timeout=120)
    if proc.returncode or not proc.stdout.strip():raise ValueError(proc.stdout or proc.stderr or '本机模型无响应')
    return proc.stdout.strip()

def work(folder,opts):
    source=str(folder/'in.pdf')
    mode=opts['mode']
    if mode=='import':
        from modules.convert import import_files
        import_files(opts['paths'],str(folder/'out.pdf'));return ''
    if mode=='export':
        from modules.convert import export_pdf
        export_pdf(source,str(folder/opts['filename']),editable=opts['editable']);return ''
    d=f.open(source)
    if mode=='ocr':
        ids=range(len(d)) if opts['all'] else [opts['page']]
        n=sum(ocr(d[i]) for i in ids if not d[i].get_text().strip())
        if not n:raise ValueError('没有新识别文字，已跳过含文字层的页面')
        message=f'已识别 {n} 个词块'
    elif mode=='translate':
        from modules.typeset import translate_doc
        lang=opts['lang']
        def translate(text):
            return model('只输出译成'+lang+'的原文，不要解释，保留数字。',text)
        skipped=translate_doc(d,translate)
        message=f'已生成译稿，跳过 {skipped} 个区域。请核对后另存。'
    elif mode=='clean':
        from modules.grid import sanitize
        d=sanitize(d,opts['terms'])
        message='已生成图像副本，请逐页检查后另存'
    elif mode=='compress':
        k=opts['dpi']
        size=lambda:len(d.tobytes(garbage=4,deflate=True,use_objstms=1))
        before=size();d.rewrite_images(dpi_threshold=k+15,dpi_target=k,quality=68);after=size()
        if after>=before:raise ValueError('图片重采样没有缩小文档，已保留原画质。')
        message=f'预计减少 {100*(1-after/before):.1f}%'
    else:raise ValueError('未知任务')
    save(d,folder/'out.pdf')
    return message

def execute():
    folder=Path.cwd()
    try:
        msg=work(folder,json.loads(sys.stdin.read()))
        print(json.dumps({'ok':True,'msg':msg}),flush=True)
    except Exception as exc:
        print(json.dumps({'ok':False,'msg':str(exc) or type(exc).__name__}),flush=True)
        sys.exit(1)
