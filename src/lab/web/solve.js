"use strict";

// 浏览器用端口方程逐拍更新整列行波。Python 版本另用往返增量累加，二者可以互核。
function waves(c){
    const {step_v:v, z0_ohm:z, source_ohm:rs, load_ohm:rl, delay_ns:t}=c;
    const open=rl==="open";
    const gl=open?1:(rl-z)/(rl+z), gs=(rs-z)/(rs+z);
    const rho=Math.abs(gl), gain=gs*gl;
    const match=gl===0, total=rho===1;
    const port={gamma:gl,reflected:rho*rho,delivered:1-rho*rho,
        vswr:total?null:Math.max(rl/z,z/rl),vswr_infinite:total,
        return_loss_db:match?null:total?0:20*Math.log10(1/rho),return_loss_infinite:match};
    const history=[];
    let forward=v*z/(rs+z), backward=0, near=forward, far=0;
    for(let i=0;i<=12;i++){
        if(i%2){
            // 开路时电流为零，短路时电压为零。
            far=open?2*forward:forward*2*rl/(rl+z);
            backward=far-forward;
        }else if(i>0){
            near=(v*z+2*backward*rs)/(z+rs);
            forward=near-backward;
        }
        history.push({ns:i*t,near_v:near,far_v:far});
    }
    return {launch_v:history[0].near_v,port,source_gamma:gs,round_trip:gain,converges:Math.abs(gain)<1,
        limit_v:Math.abs(gain)===1?null:(open?v:v*rl/(rs+rl)),arrivals:history};
}

// 驻波的实、虚轴分别按 1+Γ 和 1−Γ 缩放，避开接近相消时对相近平方数求差。
function standing(gamma){
    return Array.from({length:401},(_,i)=>{
        const phase=Math.PI*i/200;
        const a=i%100===0?1+(-1)**(i/100)*gamma
            :Math.hypot((1+gamma)*Math.cos(phase),(1-gamma)*Math.sin(phase));
        return [i/400,a];
    });
}

// 用复数乘除逐支路并联，和源码按总导纳求倒数的算法交叉核对。
function parallel(a,b){
    const [r,x]=a,[s,y]=b;
    const re=r*s-x*y,im=r*y+s*x,den=(r+s)**2+(x+y)**2;
    return [(re*(r+s)+im*(x+y))/den,(im*(r+s)-re*(x+y))/den];
}
const selfHz=b=>1e9/(2*Math.PI*Math.sqrt(b.cap_nf*b.esl_nh));
function impedanceAt(c,f){
    const u=2*Math.PI*f*1e-9;
    const branch=b=>[.001*b.esr_mohm,u*b.esl_nh-1/(u*b.cap_nf)];
    const z1=parallel([.001*c.feed_mohm,u*c.feed_nh],branch(c.first));
    const z2=parallel(z1,branch(c.second));
    return [f,Math.hypot(...z1),Math.hypot(...z2)];
}
function profile(c){
    const low=1e4,high=1e9;
    const {first:a,second:b,feed_nh:L}=c;
    const first_hz=selfHz(a),second_hz=selfHz(b);
    const from=Math.max(low,Math.min(first_hz,second_hz));
    const to=Math.min(high,Math.max(first_hz,second_hz));
    const hz=new Set();
    const add=f=>{if(f>=low&&f<=high)hz.add(f)};
    for(let i=0;i<=600;i++)add(low*(high/low)**(i/600));
    add(first_hz);add(second_hz);
    for(const p of [a,b])add(1e9/(2*Math.PI*Math.sqrt((p.esl_nh+L)*p.cap_nf)));
    // 理想无损并联电纳的两个零点只用于细化取样。实际比较保留所有电阻。
    const u=a.cap_nf,w=b.cap_nf,m=u*a.esl_nh,n=w*b.esl_nh;
    const sum=m+n+L*(u+w)+Math.hypot(m-n+L*(u-w),2*L*Math.sqrt(u*w));
    for(const root of [2/sum,sum/(2*(m*n+L*(u*n+w*m)))])add(Math.sqrt(root)*1e9/(2*Math.PI));
    if(from<to)for(let i=1;i<128;i++)add(from*(to/from)**(i/128));
    const points=[...hz].sort((a,b)=>a-b).map(f=>impedanceAt(c,f));
    const mag=f=>impedanceAt(c,f)[2];
    let peak=null;
    for(let i=1;i+1<points.length;i++){
        const [x,,y]=points[i],left=points[i-1],right=points[i+1];
        if(!(x>from&&x<to&&y>left[2]&&y>right[2]))continue;
        let l=Math.max(from,left[0]),r=Math.min(to,right[0]);
        for(let k=0;k<48;k++){
            const d=(r-l)*.38196601125;
            if(mag(l+d)<mag(r-d))l+=d;else r-=d;
        }
        const [f,one,two]=impedanceAt(c,(l+r)*.5);
        const df=Math.min(.001*f,(f-from)*.5,(to-f)*.5);
        if(df>0 && two>mag(f-df)*(1+1e-10) && two>mag(f+df)*(1+1e-10) && (!peak||two>peak.both_ohm))
            peak={hz:f,single_ohm:one,both_ohm:two,ratio:two/one};
    }
    if(peak&&!hz.has(peak.hz)){
        points.push([peak.hz,peak.single_ohm,peak.both_ohm]);
        points.sort((a,b)=>a[0]-b[0]);
    }
    return {first_hz,second_hz,peak,samples:points};
}
if(typeof module==="object"&&module.exports)module.exports={waves,standing,profile,impedanceAt};
