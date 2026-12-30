//! 独立教学用多层网格搜索。输入只含匿名几何，输出必须交给独立精确几何与 EDA 重开复核。
//! 编译只需要 Rust 标准库。这里不连接编辑器，也不具备写入工程的能力。
use std::cmp::Reverse;
use std::collections::BinaryHeap;
use std::io::{self,Read};
use std::str::FromStr;
const DX:[i32;8]=[1,1,0,-1,-1,-1,0,1];
const DY:[i32;8]=[0,1,1,1,0,-1,-1,-1];
const INF:u32=u32::MAX;
fn read<T:FromStr>(t:&mut std::str::SplitWhitespace<'_>)->T{
    t.next().expect("缺少输入").parse().ok().expect("输入类型不匹配")
}
#[derive(Clone,Copy,Debug)]
struct Obstacle {
    net:u16, layers:u8, rect:bool, land:bool, a:[f64;2], b:[f64;2], radius:f64, gap:f64, via_gap:f64
}
impl Obstacle {
    fn d2(&self,x:f64,y:f64)->f64 {
        let (dx,dy)=if self.rect {
            ((self.a[0]-x).max(x-self.b[0]).max(0.), (self.a[1]-y).max(y-self.b[1]).max(0.))
        } else {
            let a=self.b[0]-self.a[0]; let b=self.b[1]-self.a[1];
            let l=a*a+b*b;
            let t=if l<1e-9 {0.} else {(((x-self.a[0])*a+(y-self.a[1])*b)/l).clamp(0.,1.)};
            (x-self.a[0]-t*a,y-self.a[1]-t*b)
        };
        dx*dx+dy*dy
    }
}
#[derive(Clone,Copy)]
struct Pad {x:i32,y:i32,mask:u8}
struct Task {
    id:u16, allowed:u8, preferred:u8, width:f64, change:u32, bend:u32, penalty:u32,
    seeds:Vec<Pad>, budget:usize, follow:u16
}
struct Grid {
    pitch:f64, nx:usize, ny:usize,n:usize,depth:usize, edge:f64, via_edge:f64,
    via_dia:f64, via_gap:f64, gap:f64, via_vs_line:f64, extra:f64,
    fixed:Vec<Obstacle>,
    forbidden:Vec<u8>, drilled:Vec<u8>, goals:Vec<u8>, affinity:Vec<u8>,
    cost:Vec<u32>, parent:Vec<u32>, visited:Vec<usize>,
    heap:BinaryHeap<Reverse<(u32,u32,u32)>>, visits:usize,
}
impl Grid {
    fn cell(&self,x:i32,y:i32)->usize { y as usize*self.nx+x as usize }
    fn point(&self,i:usize)->(i32,i32,usize){
        ((i%self.nx) as i32, ((i%self.n)/self.nx) as i32, i/self.n)
    }
    fn mark(&mut self,o:Obstacle,t:&Task){
        let same=o.net==t.id;
        let follow=t.follow!=0 && o.net==t.follow && !o.land;
        if same && !o.land {return}
        let copper=o.radius+o.gap+t.width/2.+self.extra;
        let hole=o.radius+o.via_gap+self.via_dia/2.+0.18;
        let guide=if follow {copper+self.pitch*3.1} else {0.};
        let reach=copper.max(hole).max(guide);
        let start=|a:f64,b:f64|((a.min(b)-reach)/self.pitch).floor().max(0.) as usize;
        let end=|a:f64,b:f64,dim:usize|(((a.max(b)+reach)/self.pitch).ceil() as usize).min(dim-1);
        let x0=start(o.a[0],o.b[0]); let x1=end(o.a[0],o.b[0],self.nx);
        let y0=start(o.a[1],o.b[1]); let y1=end(o.a[1],o.b[1],self.ny);
        // 沿长斜线按行收窄搜索范围，依然逐点计算真实距离。
        for y in y0..=y1 {
            let yy=y as f64*self.pitch;
            let (mut lo,mut hi)=(x0,x1);
            let (dx,dy)=(o.b[0]-o.a[0],o.b[1]-o.a[1]);
            if !o.rect && dy.abs()>2.*reach && dx.abs()>reach {
                let center=o.a[0]+dx*(yy-o.a[1])/dy;
                let radius=reach*(1.+(dx/dy).abs());
                lo=lo.max(((center-radius)/self.pitch).floor().max(0.)as usize);
                hi=hi.min(((center+radius)/self.pitch).ceil()as usize);
            }
            for x in lo..=hi {
                let i=y*self.nx+x;
                let d=o.d2(x as f64*self.pitch,yy);
                if !same && d<copper*copper {self.forbidden[i]|=o.layers;}
                if d<hole*hole {self.drilled[i]=1;}
                if follow && d<guide*guide {self.affinity[i]|=o.layers;}
            }
        }
    }
    fn setup(&mut self,t:&Task){
        self.forbidden.fill(0);
        self.goals.fill(0);
        self.affinity.fill(0);
        self.drilled.fill(0);
        self.visits=0;
        let width=self.edge+t.width/2.+self.extra;
        let limit=self.via_edge+self.via_dia/2.+0.2;
        for y in 0..self.ny {
            let dy=y.min(self.ny-1-y);
            for x in 0..self.nx {
                let d=x.min(self.nx-1-x).min(dy) as f64*self.pitch;
                let i=y*self.nx+x;
                if d<width {self.forbidden[i]=255;}
                if d<limit {self.drilled[i]=1;}
            }
        }
        for k in 0..self.fixed.len(){self.mark(self.fixed[k],t)}
    }
    fn reset(&mut self){
        for i in self.visited.drain(..){self.cost[i]=INF;}
        self.heap.clear()
    }
    fn update(&mut self,k:usize,g:u32,prev:usize,h:u32){
        if self.cost[k]<=g{return}
        if self.cost[k]==INF{self.visited.push(k);}
        self.cost[k]=g;
        self.parent[k]=prev as u32;
        self.heap.push(Reverse((g.saturating_add(h),g,k as u32)));
    }
    fn search(&mut self,t:&Task,src:Pad,dest:Pad)->Option<Vec<usize>>{
        self.reset();
        let target_step=|x:i32,y:i32,layer:usize|->u32 {
            let u=(dest.x-x).unsigned_abs();let v=(dest.y-y).unsigned_abs();
            // 树上其余格点也可提前结束。这是带方向偏好的可行解，不保证全局最优。
            ((100*u.max(v)+41*u.min(v))*111)/100+
              if (1<<layer)&dest.mask==0 {t.change} else {0}
        };
        let a=self.cell(src.x,src.y);
        for l in 0..self.depth {
            if (1<<l)&src.mask&t.allowed&!self.forbidden[a] !=0 {
                let idx=a+self.n*l;
                self.update(idx,0,idx,target_step(src.x,src.y,l));
            }
        }
        while let Some(Reverse((_,g,k)))=self.heap.pop(){
            let k=k as usize;
            if g!=self.cost[k]{continue}
            self.visits+=1;
            if self.visits>t.budget{return None}
            let (x,y,l)=self.point(k);
            let bit=1u8<<l;
            let i=k%self.n;
            if self.goals[i]&bit!=0{
                let mut path=vec![k];
                while self.parent[*path.last().unwrap()] as usize!=*path.last().unwrap(){
                    path.push(self.parent[*path.last().unwrap()] as usize);
                }
                return Some(path)
            }
            let prev=self.parent[k] as usize;
            let (px,py,pl)=self.point(prev);
            for dir in 0..8 {
                let xx=x+DX[dir];let yy=y+DY[dir];
                if xx<0||yy<0||xx>=self.nx as i32||yy>=self.ny as i32{continue}
                let b=self.cell(xx,yy);
                let next=b+l*self.n;
                if self.forbidden[b]&bit!=0 || next==prev {continue}
                let mut step=if dir%2==0 {100} else {141};
                if t.preferred&bit==0{step+=t.penalty;}
                if t.follow!=0 && self.affinity[b]&bit==0 {step+=28;}
                if prev!=k && pl==l && (x-px!=DX[dir] || y-py!=DY[dir]){
                    let cos=(x-px)*DX[dir]+(y-py)*DY[dir];
                    if cos<0 {continue}
                    step+=t.bend*(if cos==0{3}else{1});
                }
                let new=g+step;
                if self.cost[next]>new{
                    self.update(next,new,k,target_step(xx,yy,l));
                }
            }
            if self.drilled[i]==0 && prev/self.n==l {
                for ll in 0..self.depth {
                    let bbit=1u8<<ll;
                    if ll==l || bbit&t.allowed==0 || self.forbidden[i]&bbit!=0 {continue}
                    let nxt=i+self.n*ll;
                    self.update(nxt,g+t.change,k,target_step(x,y,ll));
                }
            }
        }
        None
    }
    fn trace(&mut self,t:&Task,path:&[usize],ops:&mut Vec<Obstacle>){
        let is_all=((1u16<<self.depth)-1)as u8;
        let xy=|x:i32,y:i32,p:f64|[x as f64*p,y as f64*p];
        let mut first=0;
        for k in 0..path.len(){
            let cur=path[k];
            let (x,y,l)=self.point(cur);
            self.goals[cur%self.n]|=1<<l;
            if k==0{continue}
            let (xx,yy,ll)=self.point(path[k-1]);
            if ll!=l {
                let c=xy(x,y,self.pitch);
                let via=Obstacle{net:t.id,layers:is_all,rect:false,land:true,a:c,b:c,
                     radius:self.via_dia/2.,gap:self.via_vs_line,via_gap:self.via_gap};
                self.mark(via,t);
                ops.push(via);
                self.goals[cur%self.n]=is_all;
                first=k;
                continue;
            }
            if k+1!=path.len() {
                let (nx,ny,nl)=self.point(path[k+1]);
                if nl==l && nx-x==x-xx && ny-y==y-yy{continue}
            }
            let (sx,sy,_)=self.point(path[first]);
            if sx!=x || sy!=y {
                ops.push(Obstacle{net:t.id,layers:1<<l,rect:false,land:false,
                    a:xy(sx,sy,self.pitch),b:xy(x,y,self.pitch),radius:t.width/2.,gap:self.gap,via_gap:self.via_vs_line});
            }
            first=k;
        }
    }
    fn route(&mut self,t:&Task)->(bool,Vec<Obstacle>,Vec<usize>){
        self.setup(t);
        let mut ops=Vec::new();
        let mut left:Vec<usize>=(1..t.seeds.len()).collect();
        let mut reached=vec![0];
        let root=t.seeds[0];
        let origin=self.cell(root.x,root.y);
        self.goals[origin]=root.mask;
        let mut blocked=Vec::new();
        while !left.is_empty(){
            // 下一次优先尝试靠近已连通树的端口。遇阻时保留真实缺口，整网失败不加入场域。
            let mut best=(i64::MAX,0,0);
            for &n in &left {
                let s=t.seeds[n];
                for &p in &reached {
                    let d=t.seeds[p];
                    let dx=(d.x-s.x) as i64;let dy=(d.y-s.y)as i64;
                    best=best.min((dx*dx+dy*dy,n,p));
                }
            }
            let (_,idx,dest)=best;
            let s=t.seeds[idx];
            left.retain(|&p|p!=idx);
            if let Some(path)=self.search(t,s,t.seeds[dest]) {
                self.trace(t,&path,&mut ops);
                let p=self.cell(s.x,s.y);
                self.goals[p]|=s.mask;
                reached.push(idx);
            } else {
                blocked.push(idx);
                if self.visits>=t.budget {blocked.extend(left);break}
            }
        }
        if blocked.is_empty(){self.fixed.extend_from_slice(&ops);}
        (blocked.is_empty(),ops,blocked)
    }
}
fn main(){
    let mut data=String::new();
    io::stdin().take(6_000_000).read_to_string(&mut data).expect("输入错误");
    let mut t=data.split_whitespace();
    assert_eq!(t.next(),Some("PMGRID1"));
    let pitch:f64=read(&mut t);let x:f64=read(&mut t);let y:f64=read(&mut t);let depth:usize=read(&mut t);
    assert!((2.0..=10.0).contains(&pitch) && (2..=8).contains(&depth));
    assert!(x.is_finite() && y.is_finite() && x>50. && y>50. && x.max(y)<=8000.);
    let nx=(x/pitch).floor() as usize+1;let ny=(y/pitch).floor() as usize+1;
    let n=nx*ny;
    assert!(n*depth<=18_000_000,"格点数量超过上限");
    let mut g=Grid{pitch,nx,ny,n,depth,edge:read(&mut t),via_edge:read(&mut t),via_dia:read(&mut t),
        via_gap:read(&mut t),gap:read(&mut t),via_vs_line:read(&mut t),extra:read(&mut t),
        fixed:Vec::new(),forbidden:vec![0;n],drilled:vec![0;n],goals:vec![0;n],affinity:vec![0;n],
        cost:vec![INF;n*depth],parent:vec![0;n*depth],visited:Vec::new(),heap:BinaryHeap::new(),visits:0};
    let objects:usize=read(&mut t);
    assert!(objects<=12000);
    for _ in 0..objects {
        let o=Obstacle{net:read(&mut t),layers:read(&mut t),rect:read::<u8>(&mut t)==1,land:read::<u8>(&mut t)==1,
                       a:[read(&mut t),read(&mut t)],b:[read(&mut t),read(&mut t)],
                       radius:read(&mut t),gap:read(&mut t),via_gap:read(&mut t)};
        assert!(o.a.iter().chain(o.b.iter()).all(|v|v.is_finite()));
        g.fixed.push(o);
    }
    let tasks:usize=read(&mut t);assert!(tasks<=512);
    for _ in 0..tasks {
        let mut job=Task{id:read(&mut t),allowed:read(&mut t),preferred:read(&mut t),
          width:read(&mut t),change:read(&mut t),bend:read(&mut t),penalty:read(&mut t),
          budget:read(&mut t),follow:read(&mut t),seeds:Vec::new()};
        assert!(job.id>0 && job.allowed>0 && job.budget<=12_000_000 &&
             job.change<=100000 && job.bend<=10000 && job.penalty<=1000 && job.width>0. && job.width<=150.);
        let pads:usize=read(&mut t);assert!((2..=1024).contains(&pads));
        for _ in 0..pads{
            let p=Pad{x:(read::<f64>(&mut t)/pitch).round()as i32,y:(read::<f64>(&mut t)/pitch).round() as i32,
                  mask:read(&mut t)};
            assert!(p.x>0 && p.y>0 && (p.x as usize)<nx && (p.y as usize)<ny && p.mask & job.allowed!=0);
            job.seeds.push(p)
        }
        let (ok,ops,miss)=g.route(&job);
        if ok{
            println!("N {} {} {}",job.id,g.visits,ops.len());
            for o in ops {
                if o.land {
                    println!("V {:.5} {:.5}",o.a[0],o.a[1]);
                } else {
                    println!("L {} {:.5} {:.5} {:.5} {:.5}",o.layers.trailing_zeros(),o.a[0],o.a[1],o.b[0],o.b[1]);
                }
            }
        }else{
            println!("F {} {} {}",job.id,g.visits,miss.iter().map(usize::to_string).collect::<Vec<_>>().join(" "));
        }
    }
    assert!(t.next().is_none(),"尾部输入未消费");
}
