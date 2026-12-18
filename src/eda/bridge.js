// 本文件在专业版的 invoke 命令空间运行。输入只按数据解释，不执行用户提供的脚本。
const {action, context, data, expected} = __CLI__.args;
const env = eda.sys_Environment, project = eda.dmt_Project, ui = eda.dmt_EditorControl;
const requireState = (ok, why) => { if (!ok) throw Error(why); };
requireState(env.isOfflineMode() && !env.isOnlineMode() && !env.isHalfOfflineMode(), '只在全离线模式中运行');
const current = await project.getCurrentProjectInfo();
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
    name:p.pinName, direction:p.rotation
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
if(action==='view'){
    if(data.bounds) requireState(await ui.zoomToRegion(...data.bounds),'视图缩放失败');
    else await ui.zoomToAllPrimitives();
    await new Promise(r=>setTimeout(r,700));
    const image=await ui.getCurrentRenderedAreaImage();
    return {mime:image.type,bytes:Array.from(new Uint8Array(await image.arrayBuffer()))};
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
throw Error('不支持的命令');
