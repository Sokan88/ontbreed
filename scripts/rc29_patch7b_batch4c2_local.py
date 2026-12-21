#!/usr/bin/env python3
"""Operator-only local companion. No web server, socket, DSH/MCP/Agent bridge or data export."""
import argparse,json,sys,threading,queue
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from engine.p7b4c2_live import execute_selected,inspect_node,summary,SEEDS
from engine.p7b4c2_sources import run_source,TAXA


def local_ui(a):
    import tkinter as tk
    from tkinter import ttk
    w=tk.Tk();w.title('OntBreeding · 4C2A 本地科研台（独立进程，非 DSH）');w.geometry('1200x790');w.minsize(900,600)
    ttk.Label(w,text='仅本地科研 · 不写历史知识或 P7 库 · 不接入 Agent / HTTP / 导出 · 完整科学判断 UNKNOWN').pack(fill='x',padx=12,pady=8)
    status=tk.StringVar(value='请选择科研路径，实际运行后才显示对象。');ttk.Label(w,textvariable=status,wraplength=1000).pack(fill='x',padx=12,pady=4)
    tabs=ttk.Notebook(w);tabs.pack(fill='both',expand=True,padx=12,pady=8)
    rt=ttk.Frame(tabs);src=ttk.Frame(tabs);tabs.add(rt,text='实时路径与节点证据');tabs.add(src,text='原始表达/表型来源（本地）')
    q=queue.Queue();busy=False;current=None;node_map={};controls=[]
    def text(parent):
        f=ttk.Frame(parent);f.pack(fill='both',expand=True);t=tk.Text(f,wrap='word',state='disabled');s=ttk.Scrollbar(f,command=t.yview);t.configure(yscrollcommand=s.set);s.pack(side='right',fill='y');t.pack(side='left',fill='both',expand=True);return t
    def show(t,v):
        t.configure(state='normal');t.delete('1.0','end');t.insert('end',v if isinstance(v,str) else json.dumps(v,ensure_ascii=False,indent=2,allow_nan=False));t.configure(state='disabled')
    def start(fn,done,clear):
        nonlocal busy
        if busy:return
        busy=True;clear();status.set('正在重新读取已锁定本地来源；未完成前不显示旧结果。')
        for c in controls:c.configure(state='disabled')
        def worker():
            try:q.put((True,fn(),done))
            except Exception as exc:q.put((False,type(exc).__name__,done))
        threading.Thread(target=worker,daemon=True).start()
    def poll():
        nonlocal busy
        try:
            ok,v,done=q.get_nowait();busy=False
            for c in controls:c.configure(state='readonly' if isinstance(c,ttk.Combobox) else 'normal')
            if ok:
                try:done(v);status.set('已完成本次本地读取；不是完整科学结论。')
                except Exception as exc:status.set('结果渲染失败：'+type(exc).__name__)
            else:status.set('BLOCKED / '+v+'；没有用旧结果或空结果冒充通过。')
        except queue.Empty:pass
        w.after(100,poll)
    bar=ttk.Frame(rt);bar.pack(fill='x',pady=5);route=tk.StringVar(value='acid')
    ttk.Label(bar,text='科研路径 ID（原19条）：').pack(side='left');choose=ttk.Combobox(bar,textvariable=route,values=list(SEEDS),state='readonly',width=16);choose.pack(side='left');controls.append(choose)
    split=ttk.Panedwindow(rt,orient='horizontal');split.pack(fill='both',expand=True)
    lf=ttk.Frame(split);rf=ttk.Frame(split);split.add(lf,weight=1);split.add(rf,weight=2)
    nodes=ttk.Treeview(lf,columns=('kind','label'),show='headings',selectmode='browse');nodes.heading('kind',text='类型');nodes.heading('label',text='精确来源标签');nodes.column('kind',width=145);nodes.column('label',width=240);ys=ttk.Scrollbar(lf,command=nodes.yview);nodes.configure(yscrollcommand=ys.set);ys.pack(side='right',fill='y');nodes.pack(fill='both',expand=True)
    detail=text(rf)
    def clear_route():
        nonlocal current
        current=None;node_map.clear();nodes.delete(*nodes.get_children());show(detail,'尚未得到当前路径的新结果。')
    def loaded(result):
        nonlocal current
        current=result
        for i,n in enumerate([result['anchor']]+result['overlay']['nodes']):
            k=str(i);node_map[k]=n['id'];label=n.get('key',n.get('label',n.get('title',n['id'])))
            nodes.insert('','end',iid=k,values=(n.get('type','历史问题节点'),str(label)))
        show(detail,{'question':result['question'],'summary':summary(result),'boundaries':'点击对象查看关系、来源与审核状态；原图未改写。'})
    def selected(_=None):
        if current is not None and nodes.selection():show(detail,inspect_node(current,node_map[nodes.selection()[0]]))
    nodes.bind('<<TreeviewSelect>>',selected)
    def trigger():
        rid=route.get();start(lambda:execute_selected(a.db,a.assets,rid),loaded,clear_route)
    b=ttk.Button(bar,text='实际执行所选路径',command=trigger);b.pack(side='left',padx=6);controls.append(b)
    choose.bind('<<ComboboxSelected>>',lambda _:clear_route())
    def use_label():
        if current is None or not nodes.selection():return
        n=inspect_node(current,node_map[nodes.selection()[0]])['node']
        if n.get('type') not in ('GeneAnnotationRecord','Transcript') or not isinstance(n.get('key'),str):
            status.set('请选择 GeneAnnotationRecord 或 Transcript；不自动猜测基因身份。');return
        fields['feature'].set(n['key']);tabs.select(src);status.set('仅复制精确来源标签作为表达查询候选；不证明 feature 与基因/转录本同一。')
    c=ttk.Button(bar,text='用选中分子标签查表达',command=use_label);c.pack(side='left',padx=6);controls.append(c)
    # Source pane: all restricted fields remain in this local desktop process.
    top=ttk.Frame(src);top.pack(fill='x',pady=5);fields={}
    def field(label,key,row,default='',values=None):
        ttk.Label(top,text=label).grid(row=row,column=0,sticky='w',padx=4,pady=4);v=tk.StringVar(value=default);fields[key]=v
        widget=ttk.Combobox(top,textvariable=v,values=values,state='readonly',width=28) if values else ttk.Entry(top,textvariable=v,width=80)
        widget.grid(row=row,column=1,sticky='ew',padx=4);controls.append(widget)
    top.columnconfigure(1,weight=1)
    field('表达数据集','dataset',0,'SRR3384922_TPM',('SRR3384922_TPM','GSE345841_CPM'));field('精确 feature ID（不自动转换转录本/基因）','feature',1)
    field('表型物种','taxon',2,TAXA[0],TAXA);field('表型来源（从目录中复制精确 source）','source',3);field('材料 accession 精确标签','accession',4);field('性状精确原标签','trait',5)
    buttons=ttk.Frame(src);buttons.pack(fill='x');output=text(src)
    def do_source(rid,op):
        is_expr=rid=='expression_apple';args=(a.expression_source,a.expression_license,a.expression_pin) if is_expr else (a.phenotype_source,a.phenotype_license,a.phenotype_pin)
        if not all(args):show(output,'BLOCKED：请使用已有的本地源目录、许可记录和精确许可哈希启动。');return
        kw={k:fields[k].get() for k in (('dataset','feature') if op=='expression' else ('taxon','source','accession','trait') if op=='phenotype' else ('taxon','source','accession') if op=='pedigree' else ())}
        start(lambda:run_source(rid,*args,op,**kw),lambda r:show(output,r),lambda:show(output,'尚未得到本次来源查询结果。'))
    for label,rid,op in [('查表达来源','expression_apple','expression'),('浏览表型来源/性状目录','phenotype_apple_bundle','catalog'),('查表型记录与冲突组','phenotype_apple_bundle','phenotype'),('查来源系谱标签','phenotype_apple_bundle','pedigree')]:
        c=ttk.Button(buttons,text=label,command=lambda r=rid,o=op:do_source(r,o));c.pack(side='left',padx=4,pady=5);controls.append(c)
    show(output,'许可不自动授予；TPM/CPM 分离，REFPOP/BLUP 非单果观测，跨物种与材料身份仍未建立。')
    def close():
        if busy:status.set('正在本地只读查询；完成后可关闭窗口。')
        else:w.destroy()
    w.protocol('WM_DELETE_WINDOW',close);w.after(100,poll);w.mainloop()


def main():
    p=argparse.ArgumentParser();p.add_argument('--db',required=True);p.add_argument('--assets',required=True);p.add_argument('--confirm-local-only',action='store_true');p.add_argument('--route',choices=list(SEEDS),help='Headless aggregate-only live route smoke (no private output)')
    for prefix in ('expression','phenotype'):
        for suffix in ('source','license','pin'):p.add_argument('--'+prefix+'-'+suffix)
    a=p.parse_args()
    if not a.confirm_local_only:p.error('explicit operator local-only confirmation required')
    for r in ('expression','phenotype'):
        vals=[getattr(a,r+'_'+k) for k in ('source','license','pin')]
        if any(vals) and not all(vals):p.error('source, existing permission record, and independent pin must be supplied together')
    try:
        if a.route:print(json.dumps(summary(execute_selected(a.db,a.assets,a.route)),ensure_ascii=False));return 0
        local_ui(a);return 0
    except Exception as e:print('BLOCKED: '+type(e).__name__,file=sys.stderr);return 1
if __name__=='__main__':raise SystemExit(main())
