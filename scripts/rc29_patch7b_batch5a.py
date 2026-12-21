#!/usr/bin/env python3
"""Local operator task window. No server, export, or private values on stdout."""
import argparse,json,sys,threading,queue
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine.p7b5_tasks import run_local,FIELDS,receipt,aggregate_matches

def ui(a):
    import tkinter as tk
    from tkinter import ttk
    w=tk.Tk();w.title('OntBreeding · T01 真实来源材料筛选（独立本地）');w.geometry('1180x800')
    status=tk.StringVar(value='加载许可内观测来源；不含 BLUP / OOF。');ttk.Label(w,textvariable=status,wraplength=1100).pack(fill='x',padx=12,pady=8)
    args=(a.phenotype_source,a.phenotype_license,a.phenotype_pin);q=queue.Queue();busy=False;scopes=[];widgets=[]
    frame=ttk.Frame(w);frame.pack(fill='x',padx=12)
    ttk.Label(frame,text='精确来源/物种/性状/单位/年份/处理/重复/方法（None 为未登记）').pack(anchor='w')
    choice=ttk.Combobox(frame,state='readonly',width=130);choice.pack(fill='x');widgets.append(choice)
    bar=ttk.Frame(frame);bar.pack(fill='x',pady=8)
    direction=ttk.Combobox(bar,values=('at_most','at_least'),state='readonly',width=14);direction.set('at_most');direction.pack(side='left');widgets.append(direction)
    ttk.Label(bar,text='来源原单位阈值').pack(side='left',padx=6);threshold=ttk.Entry(bar,width=15);threshold.pack(side='left');widgets.append(threshold)
    do_join=tk.BooleanVar(value=False);cb=ttk.Checkbutton(bar,text='同时核查同来源 P7 样本候选（较慢）',variable=do_join);cb.pack(side='left',padx=8);widgets.append(cb)
    out=tk.Text(w,wrap='word',state='disabled');out.pack(fill='both',expand=True,padx=12,pady=8)
    def show(v):
        out.configure(state='normal');out.delete('1.0','end');out.insert('1.0',v);out.configure(state='disabled')
    def start(fn,done):
        nonlocal busy
        if busy:return
        busy=True;show('正在重新读取并检查权限/完整性，不显示旧结果。');status.set('执行中')
        for x in widgets:x.configure(state='disabled')
        def worker():
            try:q.put((True,fn(),done))
            except Exception as e:q.put((False,type(e).__name__,done))
        threading.Thread(target=worker,daemon=True).start()
    def loaded(v):
        scopes[:]=[x[0] for x in v['strata']];choice['values']=[json.dumps(dict(zip(FIELDS,x)),ensure_ascii=False)+' · rows='+str(n) for x,n in v['strata']]
        if scopes:choice.current(0)
        show('请选择精确观测范围和阈值。这里是来源记录筛选，不是亲本推荐。未核实单位与测量含义时不得解释为通用育种性状。')
    def result(v):
        lines=['来源筛选结果（仅本地）',json.dumps(v['scope'],ensure_ascii=False),f"阈值 {v['direction']} {v['threshold']}；符合条件 {len(v['candidates'])}；排除 {len(v['excluded'])}", '材料来源标签 | 来源数值 | 记录哈希 | 样本标签候选（非生物身份）']
        for r in v['candidates']:
            ms='; '.join(x['dataset']+':'+x['candidate_matches'].get(r['accession'],'NO_MATCH') for x in v.get('genotype_candidate_matching',[]))
            lines.append(f"{r['accession']} | {r['source_value']} | {r['projection_sha256']} | {ms}")
        lines.append('\n排除明细（重复不折叠）：');lines.extend(f"{x['accession']} | {x['reason']} | {x['projections']}" for x in v['excluded'])
        lines.append('\n完整材料身份、跨研究可比性、亲本推荐和遗传效应均 UNKNOWN。');show('\n'.join(lines))
    def trigger():
        try:
            i=choice.current();v=float(threshold.get());d=direction.get();join=do_join.get()
            if i<0 or (join and not a.db):raise ValueError()
        except ValueError:status.set('需要选择范围、有效阈值；样本匹配需要 --db。');return
        start(lambda:run_local(*args,scope=scopes[i],direction=d,threshold=v,db=a.db if join else None),result)
    b=ttk.Button(bar,text='实际筛选材料',command=trigger);b.pack(side='left');widgets.append(b)
    def poll():
        nonlocal busy
        try:
            ok,v,done=q.get_nowait();busy=False
            for x in widgets:x.configure(state='readonly' if isinstance(x,ttk.Combobox) else 'normal')
            if ok:done(v);status.set('本次执行完成；来源筛选不等于科学因果或亲本推荐。')
            else:show('BLOCKED / '+v);status.set('未得到合法本次结果')
        except queue.Empty:pass
        w.after(100,poll)
    def close():
        if busy:status.set('正在核验本地数据，完成后关闭。')
        else:w.destroy()
    w.protocol('WM_DELETE_WINDOW',close);w.after(50,lambda:start(lambda:run_local(*args),loaded));w.after(100,poll);w.mainloop()

def main():
    p=argparse.ArgumentParser();p.add_argument('--phenotype-source',required=True);p.add_argument('--phenotype-license',required=True);p.add_argument('--phenotype-pin',required=True);p.add_argument('--db');p.add_argument('--confirm-local-only',action='store_true');p.add_argument('--task',help='Private JSON: scope (ordered 8 fields), direction, threshold. Aggregate-only stdout.');p.add_argument('--diagnostic-smoke',action='store_true',help='Aggregate-only data-dependence smoke + optional all-source genotype label matching');a=p.parse_args()
    if not a.confirm_local_only:p.error('local operator only')
    try:
        if a.diagnostic_smoke:
            if a.task:raise ValueError('choose either task or smoke')
            print(json.dumps(run_local(a.phenotype_source,a.phenotype_license,a.phenotype_pin,db=a.db,diagnostic=True),ensure_ascii=False,allow_nan=False));return 0
        if not a.task:ui(a);return 0
        t=json.loads(Path(a.task).read_text(encoding='utf-8-sig'))
        if set(t)!={'scope','direction','threshold'}:raise ValueError('invalid task keys')
        v=run_local(a.phenotype_source,a.phenotype_license,a.phenotype_pin,db=a.db,**t);r=receipt(v)
        r['genotype_candidate_matching']=aggregate_matches(v.get('genotype_candidate_matching',[]))
        print(json.dumps(r,ensure_ascii=False,allow_nan=False));return 0
    except Exception as e:print('BLOCKED: '+type(e).__name__,file=sys.stderr);return 1
if __name__=='__main__':raise SystemExit(main())
