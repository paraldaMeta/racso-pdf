from types import SimpleNamespace
import pymupdf as f
class Grid:
    def __init__(self,page,rows):
        self.rows=[SimpleNamespace(cells=r) for r in rows]
        self.row_count=len(rows);self.col_count=len(rows[0])
        self.data=[[page.get_textbox(f.Rect(c)) if c else None for c in r] for r in rows]
    def extract(self):return self.data

def ruled(page):
    lines=set()
    def add(x,y,u,v):
        if abs(x-u)<1 and abs(y-v)>5:lines.add((1,round(x),round(min(y,v)),round(max(y,v))))
        elif abs(y-v)<1 and abs(x-u)>5:lines.add((0,round(y),round(min(x,u)),round(max(x,u))))
    for path in page.get_drawings():
        for it in path['items']:
            if it[0]=='l':add(*it[1],*it[2])
            elif it[0]=='re':
                x,y,u,v=it[1];add(x,y,x,v);add(u,y,u,v);add(x,y,u,y);add(x,v,u,v)
        if len(lines)>1800:return []
    def intersects(a,b):
        if a[0]==b[0]:return False
        return a[2]-1<=b[1]<=a[3]+1 and b[2]-1<=a[1]<=b[3]+1
    grids=[]
    while lines:
        comp=[lines.pop()]
        for line in comp:
            attached={other for other in lines if intersects(line,other)}
            comp.extend(attached);lines-=attached
        xs,ys=[sorted({x for dr,x,_,_ in comp if dr==axis}) for axis in (1,0)]
        if min(len(xs),len(ys))<3 or len(xs)*len(ys)>20000:continue
        def edge(axis,k,lo,hi):
            return any(dr==axis and x==k and start<=lo+1 and end>=hi-1 for dr,x,start,end in comp)
        rows=[[None]*(len(xs)-1) for y in ys[:-1]]
        covered=set()
        for i,y in enumerate(ys[:-1]):
            for j,x in enumerate(xs[:-1]):
                if (i,j) in covered:continue
                if not edge(0,y,x,xs[j+1]) or not edge(1,x,y,ys[i+1]):continue
                end=next((n for n in range(j+1,len(xs)) if edge(1,xs[n],y,ys[i+1])),None)
                bottom=next((n for n in range(i+1,len(ys)) if edge(0,ys[n],x,xs[j+1])),None)
                if end and bottom:
                    rows[i][j]=(x,y,xs[end],ys[bottom])
                    covered.update((a,b) for a in range(i,bottom) for b in range(j,end))
        if len(covered)==len(rows)*len(rows[0]):
            grid=Grid(page,rows)
            if any(any(row) for row in grid.data):grids.append(grid)
    return sorted(grids,key=lambda g:g.rows[0].cells[0][1])
