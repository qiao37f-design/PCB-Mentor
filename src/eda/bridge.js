// 本文件在专业版的 invoke 命令空间运行。输入只按数据解释，不执行用户提供的脚本。
const {action, context, data, expected} = __CLI__.args;
const env = eda.sys_Environment, project = eda.dmt_Project, ui = eda.dmt_EditorControl;
const requireState = (ok, why) => { if (!ok) throw Error(why); };
requireState(env.isOfflineMode() && !env.isOnlineMode() && !env.isHalfOfflineMode(), '只在全离线模式中运行');
// 空白窗口启动时可能没有文档类型。系统库查询与工程树无关，不要求激活图纸。
const current = action==='lookup' ? null : await project.getCurrentProjectInfo();
const version = env.getEditorCurrentVersion();
if (action === 'env') return {version, offline:true, empty:!current};
if (action === 'new') {
    requireState(!current && /^PM-[a-f0-9]{12}$/.test(data.name), '需要全新独立底稿');
    const id = await project.createProject(data.name, data.name, undefined, undefined,
        'PCB-Mentor 独立离线验证工程', undefined, EDMT_ProjectFileFormat.EPRJ3);
    return {created:!!id, saved:!!id, name:data.name};
}
if (action === 'lookup') {
    requireState(!current && /^[A-Za-z0-9_.+()/ -]{2,64}$/.test(data.query), '限定系统库料号');
    const system = await eda.lib_LibrariesList.getSystemLibraryUuid();
    const found = await eda.lib_Device.search(data.query,system,undefined,undefined,12,1);
    return {items:(found||[]).map(x=>({name:x.name, uuid:x.uuid, libraryUuid:x.libraryUuid,
        supplier:x.supplierId, footprint:x.footprintName, description:x.description?.slice(0,180)}))};
}
if (!current?.friendlyName || !current.data?.length) return {ready:false};
requireState(current.friendlyName === expected, '工程名不符');
const boards = await eda.dmt_Board.getAllBoardsInfo();
if (!boards?.length) return {ready:false};
requireState(boards.length===1, '当前版本需单板工程');
const b = boards[0];
const ids = {project:current.uuid, pcb:b.pcb?.uuid, sch:b.schematic?.uuid, sheet:b.schematic?.page?.[0]?.uuid};
if (!Object.values(ids).every(Boolean)) return {ready:false};
requireState(b.schematic.page.length===1, '当前版本需单张关联图页');
if (action==='tree') return {ready:true,context:ids,version,board:b.name,
    sheets:(await eda.dmt_Schematic.getAllSchematicsInfo()).map(s=>({name:s.name,id:s.uuid}))};
requireState(Object.keys(ids).every(k=>ids[k]===context[k]), '本轮工程标识或板卡不相符');
const isSCH = async()=> (await eda.dmt_Schematic.getCurrentSchematicPageInfo())?.uuid===ids.sheet;
const isPCB = async()=> (await eda.dmt_Pcb.getCurrentPcbInfo())?.uuid===ids.pcb;
if (action==='openSCH' || action==='openPCB') {
    const sch = action==='openSCH';
    requireState(await ui.openDocument(sch?ids.sheet:ids.pcb),'文档未打开');
    requireState(sch?await isSCH():await isPCB(),'当前文档不相符');
    return {opened:true};
}
if (action==='extraSheet') {
    requireState((await eda.dmt_Schematic.getAllSchematicsInfo()).length===1,'禁止重复建图');
    const id = await eda.dmt_Schematic.createSchematic();
    return {id,saved:!!id};
}
const SC=eda.sch_PrimitiveComponent, SW=eda.sch_PrimitiveWire;
const PC=eda.pcb_PrimitiveComponent, PL=eda.pcb_PrimitiveLine, PV=eda.pcb_PrimitiveVia;
const idOf = obj=>obj.getState_PrimitiveId();
const refs = async()=> (await SC.getAll()).filter(c=>c.getState_ComponentType()!=='sheet');
const pinsOf = async c=>(await SC.getAllPinsByPrimitiveId(idOf(c))).map(p=>({
    n:String(p.pinNumber), x:Math.round(p.x*1e6)/1e6, y:Math.round(p.y*1e6)/1e6,
    name:p.pinName, direction:p.rotation, unused:p.noConnected===true
}));
const schParts = async()=>Promise.all((await refs()).map(async c=>({
    ref:c.getState_Designator(), id:idOf(c), x:c.getState_X(), y:c.getState_Y(),
    rot:c.getState_Rotation(), pins:await pinsOf(c),
    supplier:c.getState_SupplierId(), part:c.getState_ManufacturerId()
})));
if (['place','wire','sch','pinInfo'].includes(action)){
    requireState(await isSCH(),'需要激活原理图');
    if (action==='place') {
        requireState(!(await refs()).length && !(await SW.getAll()).length, '原理图非空，拒绝重复放置');
        const seen = new Set();
        for (const item of data.parts) {
            const {ref,x,y,rotation=0,uuid,libraryUuid,supplier}=item;
            requireState(/^[A-Z]+\d+$/.test(ref) && !seen.has(ref), '位号冲突');
            seen.add(ref);
            const created=await SC.create({libraryType:'3',libraryUuid,uuid},x,y,undefined,rotation,false,true,true);
            requireState(created && idOf(created), '未确认放置 '+ref);
            const fresh=await SC.get(idOf(created)), props=fresh.getState_OtherProperty();
            // 4.1.78 将料号保存在标准字段，扩展属性不含 Supplier Part。
            requireState(fresh.getState_SupplierId()===supplier,'料号不符 '+ref+' '+fresh.getState_SupplierId());
            await SC.modify(idOf(fresh),{designator:ref, otherProperty:props});
            requireState((await SC.get(idOf(fresh))).getState_Designator()===ref,'位号写入未确认');
        }
        return {parts:await schParts(),saved:await eda.sch_Document.save()};
    }
    if (action==='pinInfo') return {parts:await schParts(),wires:(await SW.getAll()).length};
    if (action==='wire') {
        requireState(!(await SW.getAll()).length, '禁止重复绘制');
        const parts=await schParts();
        const points=new Map(parts.flatMap(c=>c.pins.map(p=>[c.ref+'.'+p.n,p])));
        const nc=new Set(data.unused||[]);
        requireState(nc.size===(data.unused||[]).length && [...nc].every(k=>points.has(k)) &&
            data.wires.every(w=>!nc.has(w.pin)), '未接清单与接线冲突');
        // 只能给设计意图中逐脚列明的端口添加标记，不能按 DRC 结果批量消除告警。
        if (nc.size) for (const c of await refs()) {
            const ref=c.getState_Designator();
            for (const pin of await SC.getAllPinsByPrimitiveId(idOf(c))) {
                if (nc.has(ref+'.'+pin.pinNumber))
                    await eda.sch_PrimitivePin.modify(pin,{noConnected:true});
            }
        }
        for (const w of data.wires) {
            const p=points.get(w.pin), a=w.lines[0];
            requireState(p && p.x===a[0] && p.y===a[1] && /^[A-Za-z_][A-Za-z_0-9]*$/.test(w.net),'端点或网络非法');
            const obj=await SW.create(w.lines,w.net);
            requireState(obj && idOf(obj),'绘图未确认 '+w.pin);
        }
        return {count:(await SW.getAll()).length,saved:await eda.sch_Document.save()};
    }
    const raw=async type=>(await eda.sch_ManufactureData.getNetlistFile('mentor',type)).text();
    const components=Object.values(JSON.parse(await raw(ESYS_NetlistType.JLCEDA_PRO)).components);
    return {parts:await schParts(),wires:(await SW.getAll()).map(w=>({net:w.getState_Net(),line:w.getState_Line()})),
        map:components.map(c=>({ref:c.props.Designator,supplier:c.props['Supplier Part'],
        part:c.props['Manufacturer Part'], pins:Object.values(c.pinInfoMap).map(p=>({n:String(p.number),net:p.net}))})),
        pads:await raw(ESYS_NetlistType.PADS), drc:await eda.sch_Drc.check(true,false,true)};
}
if (action==='import') {
    requireState(await isPCB(),'需要激活 PCB');
    requireState(!(await PC.getAll()).length && !(await PL.getAll()).length && !(await PV.getAll()).length,
        '非空 PCB，禁止重放导入');
    requireState(await eda.pcb_Document.importChanges(ids.sch,true),'未确认导入');
    return {parts:(await PC.getAll()).length,saved:await eda.pcb_Document.save()};
}
if (action==='probe') {
    requireState(await isPCB(),'需要激活 PCB');
    const a=(await PC.getAll())[0],pad=(await eda.pcb_PrimitivePad.getAll())[0];
    const getters=o=>o?Object.getOwnPropertyNames(Object.getPrototypeOf(o)).filter(s=>s.startsWith('getState')):[];
    const pins=a?await PC.getAllPinsByPrimitiveId(idOf(a)):[];
    return {part:getters(a),pin:pins[0],pad:getters(pad),padData:pad?.getState_Pad?.(),box:a?.getState_BoundingBox?.(),
        layers:(await eda.pcb_Layer.getAllLayers()).filter(l=>l.type==='SIGNAL'&&l.layerStatus!==0),
        count:(await PC.getAll()).length, nets:await eda.pcb_Net.getAllNetsName()};
}
if(action==='view'||action==='schematicView'){
    requireState(action==='schematicView'?await isSCH():await isPCB(),'视图目标未激活');
    if(data.bounds) requireState(await ui.zoomToRegion(...data.bounds),'视图缩放失败');
    else await ui.zoomToAllPrimitives();
    await new Promise(r=>setTimeout(r,700));
    const image=await ui.getCurrentRenderedAreaImage();
    return {mime:image.type,bytes:Array.from(new Uint8Array(await image.arrayBuffer()))};
}
requireState(await isPCB(),'当前板卡未激活');
const base = v=>({id:idOf(v),net:v.getState_Net?.()??'',layer:v.getState_Layer?.()??null,
    locked:v.getState_PrimitiveLock?.()??null});
const at = v=>({x:v.getState_X(),y:v.getState_Y(),rot:v.getState_Rotation?.()??0});
const curve = v=>({...base(v),start:[v.getState_StartX(),v.getState_StartY()],
    end:[v.getState_EndX(),v.getState_EndY()],width:v.getState_LineWidth()});
const shape = v=>{
    const region = v.getState_ComplexPolygon?.() ?? v.getState_Polygon?.();
    const raw = region?.getSource?.() ?? region;
    return {...base(v),source:raw??null,width:v.getState_LineWidth?.()??null};
};
const detail = v=>({ref:v.getState_Designator(),...base(v),...at(v),
    supplier:v.getState_SupplierId(),part:v.getState_ManufacturerId(),
    footprint:v.getState_Footprint(),name:v.getState_Name()});
const readParts = async()=>Promise.all((await PC.getAll()).map(async v=>({...detail(v),
    pads:(await PC.getAllPinsByPrimitiveId(idOf(v))).map(p=>({id:p.primitiveId,n:String(p.padNumber),
        x:p.x,y:p.y,rot:p.rotation,net:p.net??'',layer:p.layer,shape:p.pad,drill:p.hole,
        plated:p.metallization,locked:p.primitiveLock,special:p.specialPad}))})));
const D = eda.pcb_Drc, layers=eda.pcb_Layer, make=eda.pcb_ManufactureData;
const drc=async()=>{
    const groups=await D.check(true,false,true);
    const issues=groups.flatMap(g=>g.list.flatMap(n=>n.list.map(v=>({
        group:g.name, name:n.name, kind:v.explanation?.errData?.errorType,
        rule:v.ruleName, objects:v.objs||[],ref:v.obj1?.suffix, details:v.explanation?.errData,
        a:v.obj1,b:v.obj2, x:v.x, y:v.y
    }))));
    return {groups:groups.map(g=>({name:g.name,count:g.count})),issues,pass:await D.check(true,false,false)};
};
if (action==='pcb') {
    const config=await D.getCurrentRuleConfiguration();
    const physical=await layers.getCurrentPhysicalStackingConfiguration();
    const components=await readParts();
    const consumed=new Set(components.flatMap(c=>c.pads.map(p=>p.id)));
    const pads=await eda.pcb_PrimitivePad.getAll();
    const standalone=pads.filter(v=>!consumed.has(idOf(v))).map(v=>({...base(v),...at(v),
        n:v.getState_PadNumber(),shape:v.getState_Pad(),drill:v.getState_Hole(),plated:v.getState_Metallization()}));
    const ledger=await make.getNetlistFile('mentor',ESYS_NetlistType.PADS);
    const poly=await eda.pcb_PrimitivePolyline.getAll();
    return {schema:1,unit:'mil',editor:version,components,padCount:pads.length,standalone,
        count:await layers.getTheNumberOfCopperLayers(),
        layers:(await layers.getAllLayers()).filter(l=>['SIGNAL','PLANE'].includes(l.type)&&l.layerStatus!==0),
        physical:physical??null, nets:await eda.pcb_Net.getAllNetsName(), pads:await ledger.text(),
        lines:(await PL.getAll()).map(curve), arcs:(await eda.pcb_PrimitiveArc.getAll())
            .map(v=>({...curve(v),angle:v.getState_ArcAngle()})),
        vias:(await PV.getAll()).map(v=>({...base(v),...at(v),hole:v.getState_HoleDiameter(),
            diameter:v.getState_Diameter(),type:v.getState_ViaType(),blind:v.getState_DesignRuleBlindViaName()})),
        frames:poly.filter(v=>v.getState_Layer()===EPCB_LayerId.BOARD_OUTLINE).map(shape),
        polylines:poly.filter(v=>v.getState_Layer()!==EPCB_LayerId.BOARD_OUTLINE).map(shape),
        keepouts:(await eda.pcb_PrimitiveRegion.getAll()).map(v=>({...shape(v),rules:v.getState_RuleType()})),
        fills:(await eda.pcb_PrimitiveFill.getAll()).map(v=>({...shape(v),mode:v.getState_FillMode()})),
        pours:(await eda.pcb_PrimitivePour.getAll()).map(v=>({...shape(v),mode:v.getState_PourFillMethod()})),
        poured:(await eda.pcb_PrimitivePoured.getAll()).map(v=>({source:v.getState_PourPrimitiveId(),
            regions:v.getState_PourFills().map(p=>p.getSource?.()??p)})),
        silk:(await eda.pcb_PrimitiveString.getAll()).filter(v=>[3,4].includes(v.getState_Layer()))
            .map(v=>({...base(v),...at(v),height:v.getState_FontSize(),text:v.getState_Text()})),
        rule:{name:config?.name,track:config?.config?.Physics?.Track,
            spacing:config?.config?.Spacing?.['Safe Spacing'],via:config?.config?.Physics?.['Via Size']},
        drc:await drc()};
}
if(action==='export'){
    const file=await make.getGerberFile('mentor');
    const bom=await make.getBomFile('mentor','csv');
    const coords=await make.getPickAndPlaceFile('mentor','csv','mm');
    return {bytes:Array.from(new Uint8Array(await file.arrayBuffer())),bom:await bom.text(),placement:await coords.text()};
}
if(action==='saveBoard'){
    const refs=(await PC.getAll()).map(v=>v.getState_Designator()).sort();
    requireState(refs.length&&refs.join()===data.refs.slice().sort().join(),'保存前物料不符');
    return {saved:await eda.pcb_Document.save(),refs};
}
if (action==='edit') {
    // 编辑指令只接受数据白名单。再次核对实际位号、图元、网络和锁定状态后才允许写入。
    const {ops,policy}=data;
    requireState(Array.isArray(ops)&&ops.length>0&&ops.length<=350,'无操作或超出本次修改上限');
    const known = new Set(await eda.pcb_Net.getAllNetsName());
    const parts = new Map((await PC.getAll()).map(c=>[c.getState_Designator(),c]));
    requireState(parts.size>0 && [...parts.keys()].sort().join()===policy.inventory.slice().sort().join(),'物料清单与授权不一致');
    const idsAllowed = new Set(policy.tracks||[]);
    const results=[];
    const rect = box=>{
        const [x,y,u,v]=box;
        requireState(box.length===4 && x<u && y<v && box.every(Number.isFinite),'无效矩形');
        return eda.pcb_MathPolygon.createPolygon([x,y,'L',u,y,u,v,x,v,x,y]);
    };
    const allowedNet=net=>known.has(net)&&policy.nets.includes(net);
    const isPoint=p=>Array.isArray(p)&&p.length===2&&p.every(Number.isFinite);
    for(const o of ops){
        let obj;
        requireState(policy.kinds.includes(o.kind),'未授权图元操作 '+o.kind);
        if(o.kind==='move'){
            const item=parts.get(o.ref);
            requireState(item && policy.refs.includes(o.ref) && !item.getState_PrimitiveLock(),'禁止移动 '+o.ref);
            requireState(idOf(item)===o.id && isPoint(o.to),'目标器件标识异常');
            const args={x:o.to[0],y:o.to[1]};
            if(o.rot!==undefined){
                requireState([0,90,180,270].includes(o.rot),'不支持该角度');
                args.rotation=o.rot;
            }
            if(o.lock===true){
                requireState(policy.init,'只在建立基准时设置锁');
                args.primitiveLock=true;
            }
            obj=await PC.modify(o.id,args);
            parts.set(o.ref,obj);
        }else if(o.kind==='label'){
            const part=parts.get(o.ref);
            requireState(policy.init && policy.refs.includes(o.ref) && part && idOf(part)===o.id &&
                !part.getState_PrimitiveLock() && isPoint(o.to),'未授权移动位号');
            const attrs=(await eda.pcb_PrimitiveAttribute.getAll(o.id,3)).filter(a=>
                a.getState_Key()==='Designator' && a.getState_Value()===o.ref);
            requireState(attrs.length===1 && attrs[0].getState_PrimitiveLock()===false,'位号未唯一确定或锁定');
            obj=await eda.pcb_PrimitiveAttribute.modify(idOf(attrs[0]),{x:o.to[0],y:o.to[1],rotation:0});
        }else if(o.kind==='legend'){
            requireState(policy.init && ['3V3','GND','PCB-MENTOR','SWCLK','SWDIO','VTREF','0V'].includes(o.text) && isPoint(o.to),
                '未授权标记');
            obj=await eda.pcb_PrimitiveString.create(3,...o.to,o.text,'Arial',42,6,3,0,false,0,false,false);
        }else if(o.kind==='frame'){
            const PLy=eda.pcb_PrimitivePolyline,L=EPCB_LayerId.BOARD_OUTLINE;
            requireState(policy.init && !(await PLy.getAll(undefined,L)).length && o.width>0,'板框非空');
            obj=await PLy.create('',L,rect(o.box),o.width,false);
        }else if(o.kind==='layers'){
            requireState(policy.init && [4,6,8].includes(o.count) && await layers.getTheNumberOfCopperLayers()===2,'不允许调整板层');
            await layers.setTheNumberOfCopperLayers(o.count);
            requireState(await layers.getTheNumberOfCopperLayers()===o.count,'层数设置未生效');
            results.push({kind:o.kind,count:o.count});
            continue;
        }else{
            requireState(allowedNet(o.net),'网络不在授权内 '+o.net);
            if(o.kind==='line'){
                requireState(isPoint(o.start)&&isPoint(o.end)&&o.start.join()!==o.end.join()&&o.width>0,'走线非法');
                obj=await PL.create(o.net,o.layer,...o.start,...o.end,o.width,false);
            }else if(o.kind==='via'){
                requireState(isPoint(o.at)&&o.diameter>o.hole&&o.hole>0,'过孔参数非法');
                obj=await PV.create(o.net,...o.at,o.hole,o.diameter);
            }else if(o.kind==='patch-reference'){
                // 补铜是单独授权的修复动作，不复用新建样板时的整板权限。
                const copper=await eda.pcb_PrimitiveFill.getAll();
                const ids=copper.map(idOf).sort();
                const active=(await layers.getAllLayers()).filter(l=>l.id===15);
                requireState(!policy.init && ops.length===1 && o.net==='GND' && o.layer===15 &&
                    o.width===0 && JSON.stringify(o.box)==='[1190,-603,1270,-525]' &&
                    policy.nets.length===1 && policy.kinds.length===1 &&
                    await layers.getTheNumberOfCopperLayers()===8 && active.length===1 &&
                    active[0].layerStatus===1 && active[0].locked===false &&
                    ids.length===10 && JSON.stringify(ids)===JSON.stringify(policy.ground_ids) &&
                    copper.every(item=>{const f=shape(item);return f.layer===15 && f.net==='GND' && f.locked===false;}),
                    '样板、修复对象或范围不符');
                obj=await eda.pcb_PrimitiveFill.create(o.layer,rect(o.box),o.net,0,o.width,false);
            }else if(o.kind==='fill'){
                requireState(policy.init,'不允许更换参考面');
                obj=await eda.pcb_PrimitiveFill.create(o.layer,rect(o.box),o.net,0,o.width,false);
            }else if(o.kind==='pour'){
                requireState(policy.init,'不允许覆盖铜面');
                obj=await eda.pcb_PrimitivePour.create(o.net,o.layer,rect(o.box),'solid',false,'PM_REF',5,o.width,false);
            }else if(o.kind==='trim' || o.kind==='remove'){
                const original=await PL.get(o.id);
                requireState(original && idsAllowed.has(o.id) && original.getState_Net()===o.net &&
                    !original.getState_PrimitiveLock(),'不可修改此走线');
                if(o.kind==='remove'){
                    requireState(await PL.delete(o.id),'未确认移除');
                    results.push({kind:o.kind,id:o.id});
                    continue;
                }
                const args={};
                if(o.end){requireState(isPoint(o.end),'端点错误');[args.endX,args.endY]=o.end;}
                if(o.start){requireState(isPoint(o.start),'起点错误');[args.startX,args.startY]=o.start;}
                if(o.width!==undefined){requireState(o.width>0,'非法线宽');args.lineWidth=o.width;}
                requireState(Object.keys(args).length>0,'无有效变更');
                obj=await PL.modify(o.id,args);
            }else throw Error('未知修改类型');
        }
        requireState(obj&&idOf(obj),'未确认操作 '+o.kind);
        results.push({kind:o.kind,id:idOf(obj)});
    }
    return {results,saved:await eda.pcb_Document.save()};
}
throw Error('不支持的命令');
