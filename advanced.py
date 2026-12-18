from pathlib import Path
from PySide6.QtCore import QProcess,Qt,QEventLoop
from PySide6.QtWidgets import QProgressDialog,QDialog,QVBoxLayout,QLabel,QDialogButtonBox,QTableWidget,QTableWidgetItem,QComboBox,QLineEdit
import os,sys,tempfile,json,shutil
from engine import f

def background(w,mode,target=None,**options):
    if getattr(w,'working',False):raise ValueError('请等待当前任务结束')
    w.working=True
    try:
        with tempfile.TemporaryDirectory(prefix='racso-job-') as tmp:
            folder=Path(tmp)
            if mode!='import':w.d.save(str(folder/'in.pdf'))
            if mode=='export':options['filename']='result'+Path(target).suffix
            job=QProcess(w);job.setWorkingDirectory(tmp)
            wait=QEventLoop();job.finished.connect(wait.quit);job.errorOccurred.connect(wait.quit)
            progress=QProgressDialog('正在本机处理文档…','取消',0,0,w)
            progress.setWindowModality(Qt.ApplicationModal);progress.setMinimumDuration(0)
            progress.canceled.connect(job.kill)
            args=[] if getattr(sys,'frozen',False) else [str(Path(__file__).with_name('main.py').resolve())]
            job.start(sys.executable,args+['--pdf-worker'])
            if not job.waitForStarted(5000):raise RuntimeError(job.errorString())
            job.write(json.dumps(dict(mode=mode,**options)).encode());job.closeWriteChannel()
            if job.state()!=QProcess.NotRunning:wait.exec()
            cancelled=progress.wasCanceled()
            progress.close();progress.deleteLater()
            if job.state()!=QProcess.NotRunning:job.kill();job.waitForFinished()
            stdout=bytes(job.readAllStandardOutput()).decode(errors='replace').splitlines()
            errors=bytes(job.readAllStandardError()).decode(errors='replace')
            job.deleteLater()
            if cancelled:raise ValueError('已取消。当前文档未修改。')
            if not stdout:raise RuntimeError(errors[-450:] or '后台进程未返回结果')
            status=json.loads(stdout[-1])
            if not status['ok'] or job.exitCode():raise ValueError(status['msg'])
            if target:
                files=[(folder/'out.pdf',Path(target))] if mode=='import' else [(src,Path(target).with_name(Path(target).stem+src.name[6:])) for src in folder.glob('result*')]
                if not files or any(dst.exists() for _,dst in files):raise ValueError('无输出或已有同名文件，请换名重试')
                written=[]
                try:
                    for src,dst in files:
                        with src.open('rb') as a,dst.open('xb') as b:
                            written.append(dst);shutil.copyfileobj(a,b)
                except Exception:
                    for dst in written:dst.unlink(missing_ok=True)
                    raise
            else:
                new=f.open(stream=(folder/'out.pdf').read_bytes(),filetype='pdf')
                if not len(new):raise ValueError('输出为空')
                w.mutate(lambda:setattr(w,'d',new))
                w.notify(status['msg'])
    finally:w.working=False

def forms(w):
    from modules.fields import fill,calculate
    fields={}
    for page in w.d:
        for item in page.widgets():
            if item.field_type not in (2,3,4,5,7) or item.field_flags & 1 and not calculation_source(w.d,item):continue
            key=item.field_name
            if not key:continue
            values=fields.setdefault(key,[item.field_value or '',[],item.field_type])
            if item.field_type in (2,5):
                values[1]=list(dict.fromkeys(values[1]+['Off',str(item.on_state() or 'Yes')]))
                if item.field_value not in (None,'Off',''):values[0]=item.field_value
            elif item.choice_values:values[1]=[str(s) for s in item.choice_values]
    if not fields:raise ValueError('未找到可填写的标准表单字段')
    dlg=QDialog(w);dlg.setWindowTitle('表单与计算');v=QVBoxLayout(dlg)
    v.addWidget(QLabel('可输入 =qty*price 等算式。按表格顺序计算，不执行文档脚本。'))
    table=QTableWidget(len(fields),2);table.setHorizontalHeaderLabels(['字段','内容或算式']);v.addWidget(table)
    widgets={}
    for row,(name,(value,choices,kind)) in enumerate(fields.items()):
        label=QTableWidgetItem(name);label.setFlags(Qt.ItemIsEnabled);table.setItem(row,0,label)
        if choices:
            box=QComboBox();box.addItems(choices);box.setCurrentText(str(value or 'Off'))
        else:box=QLineEdit(str(value))
        table.setCellWidget(row,1,box);widgets[name]=box
    table.setColumnWidth(0,200);table.horizontalHeader().setStretchLastSection(True)
    buttons=QDialogButtonBox(QDialogButtonBox.Ok|QDialogButtonBox.Cancel);buttons.accepted.connect(dlg.accept);buttons.rejected.connect(dlg.reject);v.addWidget(buttons)
    dlg.resize(600,440)
    if dlg.exec():
        values={k:(box.text() if isinstance(box,QLineEdit) else box.currentText()) for k,box in widgets.items()}
        for k,val in values.items():
            if val.startswith('=') and val!=fields[k][0]:values[k]=str(calculate(val[1:],values))
        skipped=standard_calcs(w.d,values)
        if skipped:
            from PySide6.QtWidgets import QMessageBox
            if QMessageBox.question(w,'存在未计算字段','无法解析下列字段的计算规则，是否继续？\n'+'、'.join(sorted(skipped)),QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:return
        changed={k:v for k,v in values.items() if v!=str(fields[k][0])}
        if changed:w.mutate(lambda:fill(w.d,changed))

def standard_calcs(doc,values):
    """Recognize declarative built-in totals only. Never run embedded JavaScript."""
    import re,math
    formulas={};skipped=set()
    for page in doc:
        for widget in page.widgets():
            script=calculation_source(doc,widget)
            if not script:continue
            m=re.fullmatch(r'\s*AFSimple_Calculate\(\s*"(SUM|PRD|AVG|MIN|MAX)"\s*,\s*new\s+Array\((.*?)\)\s*\)\s*;?\s*',script)
            if not m:skipped.add(widget.field_name);continue
            try:keys=json.loads('['+m[2]+']')
            except ValueError:skipped.add(widget.field_name);continue
            if not keys or not all(isinstance(k,str) for k in keys):skipped.add(widget.field_name);continue
            formulas[widget.field_name]=(m[1],keys)
    while formulas:
        start=len(formulas)
        for name,(op,keys) in list(formulas.items()):
            if any(k in formulas or k not in values for k in keys):continue
            nums=[float(values[k] or 0) for k in keys]
            total={'SUM':sum,'PRD':math.prod,'AVG':lambda ns:sum(ns)/len(ns),'MIN':min,'MAX':max}[op](nums)
            if not math.isfinite(total):raise ValueError('计算结果超出范围')
            values[name]=format(total,'.12g');del formulas[name]
        if start==len(formulas):break
    return skipped|set(formulas)

def calculation_source(doc,widget):
    if widget.script_calc:return widget.script_calc
    for path in ('AA/C/JS','Parent/AA/C/JS'):
        kind,src=doc.xref_get_key(widget.xref,path)
        if kind=='string':return src
        if kind=='xref':
            data=doc.xref_stream(int(src.split()[0]))
            if data:return data[:16000].decode('utf-8',errors='replace')
    return ''
