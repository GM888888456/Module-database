/* ===== 银行模块 · 页模块（懒加载） =====
 * 结构参考 astrbot_plugin_private_companion 的 pages/ 模块页 + CompanyModule：
 * 子页：账户（列表/详情/新建/记一笔/转账/冻结）/ 交易流水（筛选/冲销）/
 * 收支汇总（/v1/finance/summary）/ 账单（/statement 按月·分类·类型）/ 预算
 * （/v1/finance/budgets 限额+实时已用+超支预警）/ 信贷（/v1/finance/credit-lines
 * 授信额度 + /v1/finance/loans 贷款全生命周期：申请→审批→放款→还款→计息→
 * 结清/核销/违约）/ 对账（/v1/finance/reconciliation 账实核对）。
 * 063 起账户余额由账本触发器实时同步。样式 bk-* 前缀由 injectCss() 注入。
 * 渲染策略：首次点「银行 · 金融」才初始化；数据按子页懒加载并缓存；
 * 子页切换只切显隐；写操作后只重画当前视图，不整页重渲染。
 * 「高级操作」在面板 <details> 里复用配置驱动 ops（data-ops-for=finance）。
 */
window.BankModule = (function () {
  'use strict';

  var ACCOUNT_TYPES = {SAVINGS:'储蓄',CHECKING:'活期',CREDIT:'信贷',CREDIT_CARD:'信用卡',DIGITAL_WALLET:'数字钱包',INVESTMENT:'投资',LOAN:'贷款',ESCROW:'托管',OTHER:'其他'};
  var ACCOUNT_STATUSES = {ACTIVE:'正常',FROZEN:'冻结',CLOSED:'关闭'};
  var TX_TYPES = {INCOME:'收入',EXPENSE:'支出',TRANSFER:'转账',REFUND:'退款',PAYMENT:'付款',REVERSAL:'冲销',OTHER:'其他',TRANSFER_IN:'转入',LOAN_DISBURSE:'放款',LOAN_REPAYMENT:'还款'};
  var TX_IN = {INCOME:1,REFUND:1,TRANSFER_IN:1,LOAN_REPAYMENT:1};
  var TX_OUT = {EXPENSE:1,PAYMENT:1,TRANSFER:1,LOAN_DISBURSE:1};
  var CCY = {CNY:'¥',USD:'$',EUR:'€',HKD:'HK$',JPY:'¥',GBP:'£',CHF:'Fr',AUD:'A$',CAD:'C$'};
  var VIEWS = [['accounts','账户'],['tx','交易流水'],['summary','收支汇总'],['statement','账单'],['budgets','预算'],['credit','信贷'],['recon','对账']];
  var BUDGET_SCOPES = {CATEGORY:'分类',ACCOUNT:'账户',TOTAL:'总计'};
  var BUDGET_STATUSES = {ACTIVE:'生效',PAUSED:'暂停',CLOSED:'关闭'};
  var LOAN_TYPES = {TERM:'定期贷款',LINE:'循环额度',RECEIVABLE_PLEDGE:'应收质押',MORTGAGE:'抵押',FACTORING:'保理',OTHER:'其他'};
  var LOAN_STATUSES = {APPLIED:'申请中',UNDER_REVIEW:'审核中',APPROVED:'已审批',REJECTED:'已拒绝',DISBURSED:'已放款',REPAYING:'还款中',SETTLED:'已结清',DEFAULTED:'已违约',WRITTEN_OFF:'已核销'};
  var LOAN_STATUS_CLS = {APPLIED:'mut',UNDER_REVIEW:'warn',APPROVED:'info',REJECTED:'bad',DISBURSED:'ok',REPAYING:'ok',SETTLED:'mut',DEFAULTED:'bad',WRITTEN_OFF:'mut'};
  var CREDIT_LINE_STATUSES = {ACTIVE:'生效',FROZEN:'冻结',CLOSED:'关闭',EXPIRED:'过期'};

  var st = {
    inited:false, view:'accounts',
    accounts:null, acctMap:{}, selected:null, detail:null, detailId:null, balance:null, recent:null,
    tx:{items:[],count:0,offset:0,acct:'',type:'',tag:'',from:'',to:''},
    summary:null, sumFrom:'', sumTo:'',
    statement:null, stAcct:'', stGroup:'month', stFrom:'', stTo:'',
    budgets:null, budPeriod:'', budStatus:'',
    creditLines:null, loans:null, loanFilter:'', loanDetail:null, recon:null,
    loading:{}, error:'', loadedAt:0, rendered:{}, modalKind:''
  };

  /* ---- 基础工具 ---- */
  function esc(s){return String(s==null?'':s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
  function zh(map,k){return map[k]||k||'—';}
  function shortId(id){return id?String(id).slice(0,8):'—';}
  function fmtTs(s){return s?String(s).replace('T',' ').slice(0,16):'—';}
  function sym(c){return CCY[c]||(c?esc(c)+' ':'');}
  function money(cents,currency){
    if(cents==null||!isFinite(Number(cents)))return '—';
    var n=Number(cents),neg=n<0,v=Math.abs(n)/100;
    return (neg?'-':'')+sym(currency)+v.toLocaleString('zh-CN',{minimumFractionDigits:2,maximumFractionDigits:2});
  }
  function signed(cents,currency){
    var cls=cents>0?'in':(cents<0?'out':'zero');
    return '<span class="bk-amt '+cls+'">'+(cents>0?'+':'')+money(cents,currency)+'</span>';
  }
  function owner(){try{return ((window.ownerDefault?ownerDefault():'')||'').trim();}catch(e){return '';}}
  function tk(){try{return ((window.token?token():'')||'').trim();}catch(e){return '';}}
  function ownerQs(){var o=owner();return o?('?owner_entity_id='+encodeURIComponent(o)):'';}
  function g(id){return document.getElementById(id);}
  function val(id){var e=g(id);return e?String(e.value).trim():'';}
  function num(id){var v=val(id);return v===''?null:(isFinite(Number(v))?Number(v):null);}

  function api(method,path,body){
    var headers={'Content-Type':'application/json'};
    var t=tk();
    if(t)headers['Authorization']='Bearer '+t;
    var init={method:method,headers:headers};
    if(body!==undefined)init.body=JSON.stringify(body);
    return fetch(path,init).then(function(r){
      return r.text().then(function(txt){
        var d=null;
        try{d=JSON.parse(txt);}catch(e){d=txt;}
        if(!r.ok){
          var m='HTTP '+r.status;
          if(d&&typeof d==='object'&&d.detail!=null){
            m=(typeof d.detail==='string')?d.detail:JSON.stringify(d.detail);
          }
          var err=new Error(m);err.status=r.status;
          throw err;
        }
        return d;
      });
    });
  }

  function toast(msg,bad){
    var t=document.createElement('div');
    t.className='bk-toast '+(bad?'bad':'ok');
    t.textContent=msg;
    document.body.appendChild(t);
    setTimeout(function(){if(t.parentNode)t.parentNode.removeChild(t);},2800);
  }

  function cardHtml(inner){return '<div class="bk-card">'+inner+'</div>';}
  function loadingCard(){return cardHtml('<div class="bk-empty">加载中…</div>');}
  function errCard(){return cardHtml('<div class="bk-empty">加载失败：'+esc(st.error)+'（确认工具栏 Bearer token / owner_entity_id，或点「刷新」重试）</div>');}

  /* ---- 数据懒加载（带缓存） ---- */
  function ensure(key,path){
    if(st[key]!==null&&st[key]!==undefined)return Promise.resolve(st[key]);
    if(st.loading[key])return st.loading[key];
    st.loading[key]=api('GET',path).then(function(d){
      delete st.loading[key];
      st[key]=d;
      st.loadedAt=Date.now();
      return d;
    }).catch(function(e){
      delete st.loading[key];
      st.error=String((e&&e.message)||e);
      st.errorStatus=e&&e.status;
      paintBar();
      throw e;
    });
    return st.loading[key];
  }

  function ensureAccounts(){
    if(st.accounts)return Promise.resolve(st.accounts);
    return ensure('accounts','/v1/finance/accounts'+(owner()?ownerQs():'?limit=200')).then(function(d){
      st.accounts=(d&&d.items)||[];
      st.acctMap={};
      st.accounts.forEach(function(a){st.acctMap[a.id]=a;});
      return st.accounts;
    });
  }

  function acctName(id){var a=st.acctMap[id];return a?a.account_name:shortId(id);}

  /* 账本符号：INCOME/REFUND/TRANSFER_IN 流入，EXPENSE/PAYMENT/TRANSFER 流出，
     REVERSAL 取被冲销交易的反号（同页可查则取反，否则中性）。 */
  function txSign(t,pool){
    var ty=t.transaction_type;
    if(TX_IN[ty])return 1;
    if(TX_OUT[ty])return -1;
    if(ty==='REVERSAL'&&t.reverses_transaction_id&&pool){
      for(var i=0;i<pool.length;i++){
        if(pool[i].id===t.reverses_transaction_id){
          var rt=pool[i].transaction_type;
          if(TX_IN[rt])return -1;
          if(TX_OUT[rt])return 1;
        }
      }
    }
    return 0;
  }

  function txRow(t,pool,withAcct){
    var sign=txSign(t,pool);
    var cents=sign*(t.amount_cents||0);
    var tags=(t.tags||[]).map(function(x){return '<span class="bk-tag">'+esc(x)+'</span>';}).join('');
    var grp=t.transfer_group_id?'<span class="bk-badge info">转账</span>':'';
    var act=(t.transaction_type!=='REVERSAL')
      ?'<button class="bk-btn sm" data-rev="'+esc(t.id)+'" type="button">冲销</button>':'';
    return '<tr>'
      +'<td class="bk-nowrap bk-muted">'+esc(fmtTs(t.transaction_at))+'</td>'
      +'<td><span class="bk-tx bk-tx-'+esc(t.transaction_type)+'">'+esc(zh(TX_TYPES,t.transaction_type))+'</span>'+grp+'</td>'
      +'<td class="bk-num">'+(sign===0?'<span class="bk-amt zero">'+money(t.amount_cents,t.currency)+'</span>':signed(cents,t.currency))+'</td>'
      +'<td>'+esc(t.counterparty||'—')+'</td>'
      +'<td>'+esc(t.category||'—')+'</td>'
      +(withAcct?'<td>'+esc(acctName(t.account_id))+'</td>':'')
      +'<td>'+tags+'</td>'
      +'<td class="bk-muted">'+esc(t.note||'')+'</td>'
      +'<td>'+act+'</td>'
      +'</tr>';
  }

  function txTableHead(withAcct){
    return '<thead><tr><th>时间</th><th>类型</th><th class="bk-num">金额</th><th>对方</th><th>分类</th>'
      +(withAcct?'<th>账户</th>':'')+'<th>标签</th><th>备注</th><th></th></tr></thead>';
  }

  /* ---- 模态框 ---- */
  function openModal(kind,html){
    closeModal();
    st.modalKind=kind;
    var m=document.createElement('div');
    m.className='bk-modal';
    m.id='bk-modal';
    m.innerHTML='<div class="bk-sheet">'+html+'</div>';
    m.addEventListener('click',function(e){if(e.target===m)closeModal();});
    document.body.appendChild(m);
    document.addEventListener('keydown',modalEsc);
  }
  function modalEsc(e){if(e.key==='Escape')closeModal();}
  function closeModal(){
    var m=g('bk-modal');
    if(m&&m.parentNode)m.parentNode.removeChild(m);
    st.modalKind='';
    document.removeEventListener('keydown',modalEsc);
  }
  function sheetHead(title){return '<div class="bk-sheet-head"><strong>'+esc(title)+'</strong><button class="bk-btn sm" data-close type="button">关闭</button></div>';}

  /* ---- 动作：新建账户 ---- */
  function formNewAccount(){
    var typeOpts=Object.keys(ACCOUNT_TYPES).map(function(k){return '<option value="'+k+'">'+ACCOUNT_TYPES[k]+'</option>';}).join('');
    var stOpts=['ACTIVE','FROZEN','CLOSED'].map(function(k){return '<option value="'+k+'">'+ACCOUNT_STATUSES[k]+'</option>';}).join('');
    openModal('account',sheetHead('新建账户')
      +'<div class="bk-form">'
      +'<label>账户名 *<input id="bk-na-name" placeholder="如：招商储蓄卡"/></label>'
      +'<label>机构<input id="bk-na-inst" placeholder="如：招商银行"/></label>'
      +'<label>类型<select id="bk-na-type">'+typeOpts+'</select></label>'
      +'<label>币种<input id="bk-na-currency" value="CNY"/></label>'
      +'<label>初始余额（元）<input id="bk-na-bal" type="number" step="0.01" value="0"/></label>'
      +'<label>状态<select id="bk-na-status">'+stOpts+'</select></label>'
      +'<label>开户日<input id="bk-na-opened" type="date"/></label>'
      +'</div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="account" type="button">创建</button></div>');
  }
  function submitNewAccount(){
    var name=val('bk-na-name');
    if(!name){toast('账户名必填',true);return;}
    var o=owner();
    if(!o){toast('请先在工具栏填写 owner_entity_id',true);return;}
    var body={owner_entity_id:o,account_name:name,
      institution:val('bk-na-inst')||null,
      account_type:val('bk-na-type')||'OTHER',
      currency:(val('bk-na-currency')||'CNY').toUpperCase(),
      balance_cents:Math.round((num('bk-na-bal')||0)*100)||0,
      status:val('bk-na-status')||'ACTIVE'};
    var opened=val('bk-na-opened');
    if(opened)body.opened_on=opened;
    api('POST','/v1/finance/accounts',body).then(function(){
      closeModal();toast('账户已创建');reloadAll();
    }).catch(function(e){toast('创建失败：'+((e&&e.message)||e),true);});
  }

  /* ---- 动作：记一笔 / 冲销 ---- */
  function formRecordTx(accountId,reverseOf){
    ensureAccounts().then(function(){
      var acctOpts=st.accounts.map(function(a){
        return '<option value="'+esc(a.id)+'"'+(a.id===accountId?' selected':'')+'>'+esc(a.account_name)+'（'+esc(a.currency)+'）</option>';
      }).join('');
      var typeOpts=['INCOME','EXPENSE','TRANSFER','REFUND','PAYMENT','REVERSAL','OTHER','TRANSFER_IN']
        .map(function(k){return '<option value="'+k+'">'+TX_TYPES[k]+'</option>';}).join('');
      var revId=reverseOf?reverseOf.id:'';
      var preType=reverseOf?'REVERSAL':'EXPENSE';
      var preAmt=reverseOf?(reverseOf.amount_cents/100).toFixed(2):'';
      var preNote=reverseOf?('冲销'+zh(TX_TYPES,reverseOf.transaction_type)+' '+(reverseOf.counterparty||'')):'';
      openModal('tx',sheetHead(reverseOf?'冲销交易':'记一笔')
        +'<input type="hidden" id="bk-tx-rev" value="'+esc(revId)+'"/>'
        +'<div class="bk-form">'
        +'<label>账户 *<select id="bk-tx-acct">'+acctOpts+'</select></label>'
        +'<label>类型 *<select id="bk-tx-type">'+typeOpts+'</select></label>'
        +'<label>金额（元）*<input id="bk-tx-amt" type="number" step="0.01" min="0" placeholder="0.00" value="'+preAmt+'"/></label>'
        +'<label>对方<input id="bk-tx-cp" placeholder="收款方 / 付款方"/></label>'
        +'<label>分类<input id="bk-tx-cat" placeholder="如：餐饮 / 工资"/></label>'
        +'<label>标签<input id="bk-tx-tags" placeholder="逗号分隔，如：日常,必要"/></label>'
        +'<label>时间<input id="bk-tx-at" type="datetime-local"/></label>'
        +'<label class="full">备注<textarea id="bk-tx-note" rows="2">'+esc(preNote)+'</textarea></label>'
        +'</div>'
        +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
        +'<button class="bk-btn pri" data-act="tx" type="button">入账</button></div>');
      var typeSel=g('bk-tx-type');
      if(typeSel)typeSel.value=preType;
      if(accountId){var a=g('bk-tx-acct');if(a)a.value=accountId;}
    }).catch(function(e){toast('账户列表加载失败：'+((e&&e.message)||e),true);});
  }
  function localToIso(v){
    if(!v)return null;
    var d=new Date(v);
    return isNaN(d.getTime())?null:d.toISOString();
  }
  function submitRecordTx(){
    var accountId=val('bk-tx-acct');
    var type=val('bk-tx-type');
    var amt=num('bk-tx-amt');
    if(!accountId){toast('请选择账户',true);return;}
    if(!type){toast('请选择类型',true);return;}
    if(!(amt>0)){toast('金额需大于 0',true);return;}
    var acct=st.acctMap[accountId];
    var o=owner()||(acct?acct.owner_entity_id:'');
    if(!o){toast('无法确定 owner_entity_id',true);return;}
    var tags=val('bk-tx-tags');
    var body={owner_entity_id:o,account_id:accountId,transaction_type:type,
      amount_cents:Math.round(amt*100),
      currency:acct?acct.currency:'CNY',
      counterparty:val('bk-tx-cp')||null,
      category:val('bk-tx-cat')||null,
      tags:tags?tags.split(/[,，]/).map(function(s){return s.trim();}).filter(Boolean):[],
      note:val('bk-tx-note')||null};
    var at=localToIso(val('bk-tx-at'));
    if(at)body.transaction_at=at;
    var rev=val('bk-tx-rev');
    if(rev)body.reverses_transaction_id=rev;
    api('POST','/v1/finance/transactions',body).then(function(){
      closeModal();toast(type==='REVERSAL'?'冲销已追加（账本不改原文）':'已入账');reloadAll();
    }).catch(function(e){toast('入账失败：'+((e&&e.message)||e),true);});
  }

  /* ---- 动作：转账 ---- */
  function formTransfer(){
    ensureAccounts().then(function(){
      var active=st.accounts.filter(function(a){return a.status==='ACTIVE';});
      if(active.length<2){toast('需要至少两个正常（ACTIVE）账户才能转账',true);return;}
      var opts=active.map(function(a){return '<option value="'+esc(a.id)+'">'+esc(a.account_name)+'（'+esc(a.currency)+'）</option>';}).join('');
      openModal('transfer',sheetHead('转账（双分录）')
        +'<div class="bk-note">同 owner 账户间原子转账：源账户记 TRANSFER 流出，目的账户记 TRANSFER_IN 流入，共享一个转账组 id。</div>'
        +'<div class="bk-form">'
        +'<label>转出账户 *<select id="bk-tr-from">'+opts+'</select></label>'
        +'<label>转入账户 *<select id="bk-tr-to">'+opts+'</select></label>'
        +'<label>金额（元）*<input id="bk-tr-amt" type="number" step="0.01" min="0" placeholder="0.00"/></label>'
        +'<label>分类<input id="bk-tr-cat" placeholder="如：转账"/></label>'
        +'<label class="full">备注<input id="bk-tr-note" placeholder="选填"/></label>'
        +'</div>'
        +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
        +'<button class="bk-btn pri" data-act="transfer" type="button">确认转账</button></div>');
      var to=g('bk-tr-to');
      if(to&&active.length>1)to.value=active[1].id;
    }).catch(function(e){toast('账户加载失败：'+((e&&e.message)||e),true);});
  }
  function submitTransfer(){
    var from=val('bk-tr-from'),to=val('bk-tr-to');
    var amt=num('bk-tr-amt');
    if(!from||!to){toast('请选择转出与转入账户',true);return;}
    if(from===to){toast('转出与转入不能是同一账户',true);return;}
    if(!(amt>0)){toast('金额需大于 0',true);return;}
    var o=owner();
    var fa=st.acctMap[from];
    if(!o){toast('请先填写 owner_entity_id',true);return;}
    var body={owner_entity_id:o,from_account_id:from,to_account_id:to,
      amount_cents:Math.round(amt*100),
      currency:fa?fa.currency:'CNY',
      category:val('bk-tr-cat')||null,
      note:val('bk-tr-note')||null};
    api('POST','/v1/finance/transfers',body).then(function(d){
      closeModal();toast('转账成功：'+money(d.amount_cents,d.currency));reloadAll();
    }).catch(function(e){toast('转账失败：'+((e&&e.message)||e),true);});
  }

  /* ---- 动作：账户状态 ---- */
  function setStatus(id,status){
    api('PATCH','/v1/finance/accounts/'+id,{status:status}).then(function(){
      toast(status==='FROZEN'?'账户已冻结':'账户已恢复');reloadAll();
    }).catch(function(e){toast('更新失败：'+((e&&e.message)||e),true);});
  }

  /* ---- 动作：预算 ---- */
  function formBudget(){
    ensureAccounts().then(function(){
      var scopeOpts=['CATEGORY','ACCOUNT','TOTAL'].map(function(k){return '<option value="'+k+'">'+BUDGET_SCOPES[k]+'</option>';}).join('');
      var acctOpts='<option value="">（不限账户）</option>'+st.accounts.map(function(a){return '<option value="'+esc(a.id)+'">'+esc(a.account_name)+'</option>';}).join('');
      var period=st.budPeriod||new Date().toISOString().slice(0,7);
      openModal('budget',sheetHead('新建预算')
        +'<div class="bk-form">'
        +'<label>范围<select id="bk-bu-scope" onchange="BankModule.onScopeChange()">'+scopeOpts+'</select></label>'
        +'<label>月份 *<input id="bk-bu-period" type="month" value="'+esc(period)+'"/></label>'
        +'<label id="bk-bu-cat-wrap">分类<input id="bk-bu-cat" placeholder="如：餐饮（范围=分类时必填）"/></label>'
        +'<label id="bk-bu-acct-wrap">账户<select id="bk-bu-acct">'+acctOpts+'</select></label>'
        +'<label>限额（元）*<input id="bk-bu-limit" type="number" step="0.01" min="0" placeholder="0.00"/></label>'
        +'<label>币种<input id="bk-bu-currency" value="CNY"/></label>'
        +'<label class="full">备注<input id="bk-bu-note" placeholder="选填"/></label>'
        +'</div>'
        +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
        +'<button class="bk-btn pri" data-act="budget" type="button">创建</button></div>');
      onScopeChange();
    }).catch(function(e){toast('账户加载失败：'+((e&&e.message)||e),true);});
  }
  function onScopeChange(){
    var scope=val('bk-bu-scope');
    var cw=g('bk-bu-cat-wrap'),aw=g('bk-bu-acct-wrap');
    if(cw)cw.style.display=(scope==='CATEGORY')?'':'none';
    if(aw)aw.style.display=(scope==='ACCOUNT')?'':'none';
  }
  function submitBudget(){
    var scope=val('bk-bu-scope')||'CATEGORY';
    var period=val('bk-bu-period');
    var limit=num('bk-bu-limit');
    if(!period||!/^\\d{4}-\\d{2}$/.test(period)){toast('请选择月份（YYYY-MM）',true);return;}
    if(limit==null||limit<0){toast('请填写限额',true);return;}
    if(scope==='CATEGORY'&&!val('bk-bu-cat')){toast('分类范围需填写分类',true);return;}
    if(scope==='ACCOUNT'&&!val('bk-bu-acct')){toast('账户范围需选择账户',true);return;}
    var o=owner();
    if(!o){toast('请先填写 owner_entity_id',true);return;}
    var body={owner_entity_id:o,scope:scope,period:period,
      limit_cents:Math.round(limit*100),
      currency:(val('bk-bu-currency')||'CNY').toUpperCase(),
      note:val('bk-bu-note')||null};
    if(scope==='CATEGORY')body.category=val('bk-bu-cat');
    if(scope==='ACCOUNT')body.account_id=val('bk-bu-acct');
    api('POST','/v1/finance/budgets',body).then(function(){
      closeModal();toast('预算已创建');reloadAll();
    }).catch(function(e){toast('创建失败：'+((e&&e.message)||e),true);});
  }
  function patchBudget(id,patch){
    api('PATCH','/v1/finance/budgets/'+id,patch).then(function(){
      toast('预算已更新');reloadAll();
    }).catch(function(e){toast('更新失败：'+((e&&e.message)||e),true);});
  }
  function formEditBudget(b){
    openModal('editbudget',sheetHead('编辑预算 · '+esc(b.category||acctName(b.account_id)||BUDGET_SCOPES[b.scope]))
      +'<div class="bk-form">'
      +'<label>限额（元）<input id="bk-eb-limit" type="number" step="0.01" min="0" value="'+(b.limit_cents/100).toFixed(2)+'"/></label>'
      +'<label>状态<select id="bk-eb-status">'
      +['ACTIVE','PAUSED','CLOSED'].map(function(k){return '<option value="'+k+'"'+(k===b.status?' selected':'')+'>'+BUDGET_STATUSES[k]+'</option>';}).join('')
      +'</select></label>'
      +'<label class="full">备注<input id="bk-eb-note" value="'+esc(b.note||'')+'"/></label>'
      +'</div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="editbudget" data-id="'+esc(b.id)+'" type="button">保存</button></div>');
  }
  function submitEditBudget(id){
    var limit=num('bk-eb-limit');
    var patch={};
    if(limit!=null)patch.limit_cents=Math.round(limit*100);
    patch.status=val('bk-eb-status')||undefined;
    var note=val('bk-eb-note');
    patch.note=note=== ''?null:note;
    patchBudget(id,patch);
  }

  /* ---- 外壳 ---- */
  function injectCss(){
    if(document.getElementById('bk-style'))return;
    var s=document.createElement('style');
    s.id='bk-style';
    s.textContent=[
      '.bk{display:flex;flex-direction:column;gap:12px;}',
      '.bk-bar{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:10px 14px;display:flex;align-items:center;gap:10px;flex-wrap:wrap;box-shadow:var(--shadow-sm);}',
      '.bk-nav{display:flex;gap:4px;flex-wrap:wrap;}',
      '.bk-nav button{font-size:12.5px;font-weight:500;border:1px solid transparent;background:transparent;color:var(--text-2);padding:6px 12px;border-radius:8px;cursor:pointer;font-family:inherit;}',
      '.bk-nav button:hover{background:var(--card-2);color:var(--text);}',
      '.bk-nav button.on{background:var(--accent-soft);color:var(--accent);font-weight:600;}',
      '.bk-meta{margin-left:auto;font-size:11.5px;color:var(--muted);display:flex;align-items:center;gap:8px;}',
      '.bk-btn{font-size:12px;border:1px solid var(--line);background:var(--card);color:var(--text-2);padding:5px 11px;border-radius:8px;cursor:pointer;font-family:inherit;}',
      '.bk-btn:hover{border-color:var(--line-strong);background:var(--card-2);color:var(--text);}',
      '.bk-btn.pri{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600;}',
      '.bk-btn.pri:hover{background:var(--accent-hi);border-color:var(--accent-hi);}',
      '.bk-btn.sm{font-size:11px;padding:3px 8px;}',
      '.bk-btn:disabled{opacity:.55;cursor:wait;}',
      '.bk-err{background:var(--danger-soft);border:1px solid var(--danger);color:var(--danger);border-radius:10px;padding:9px 12px;font-size:12.5px;}',
      '.bk-card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;box-shadow:var(--shadow-sm);}',
      '.bk-card h3{margin:0 0 10px;font-size:13.5px;font-weight:650;}',
      '.bk-card h3 .hint{font-weight:400;color:var(--muted);font-size:11.5px;margin-left:8px;}',
      '.bk-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:12px;}',
      '.bk-acct{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px 16px;display:flex;flex-direction:column;gap:8px;box-shadow:var(--shadow-sm);cursor:pointer;transition:border-color .15s,box-shadow .15s,transform .15s;}',
      '.bk-acct:hover{border-color:var(--line-strong);box-shadow:var(--shadow-md);transform:translateY(-1px);}',
      '.bk-acct .top{display:flex;align-items:baseline;gap:8px;}',
      '.bk-acct .nm{font-size:14px;font-weight:650;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
      '.bk-acct .inst{font-size:11.5px;color:var(--muted);}',
      '.bk-acct .bal{font-size:20px;font-weight:700;font-variant-numeric:tabular-nums;letter-spacing:-.01em;}',
      '.bk-acct .meta{display:flex;gap:6px;flex-wrap:wrap;align-items:center;}',
      '.bk-acct .acts{display:flex;gap:6px;margin-top:2px;}',
      '.bk-badge{display:inline-block;font-size:10.5px;font-weight:600;padding:1px 7px;border-radius:6px;border:1px solid transparent;white-space:nowrap;}',
      '.bk-badge.type{color:var(--info);background:var(--info-soft);}',
      '.bk-badge.info{color:var(--info);background:var(--info-soft);}',
      '.bk-badge.ok{color:var(--ok);background:var(--ok-soft);}',
      '.bk-badge.warn{color:var(--warn);background:var(--warn-soft);}',
      '.bk-badge.bad{color:var(--danger);background:var(--danger-soft);}',
      '.bk-badge.mut{color:var(--muted);background:var(--card-2);}',
      '.bk-tx{display:inline-block;font-size:10.5px;font-weight:600;padding:1px 7px;border-radius:6px;white-space:nowrap;}',
      '.bk-tx-INCOME,.bk-tx-REFUND,.bk-tx-TRANSFER_IN{color:var(--ok);background:var(--ok-soft);}',
      '.bk-tx-EXPENSE,.bk-tx-PAYMENT,.bk-tx-TRANSFER{color:var(--danger);background:var(--danger-soft);}',
      '.bk-tx-REVERSAL{color:var(--warn);background:var(--warn-soft);}',
      '.bk-tx-OTHER{color:var(--muted);background:var(--card-2);}',
      '.bk-amt{font-variant-numeric:tabular-nums;font-weight:600;}',
      '.bk-amt.in{color:var(--ok);}.bk-amt.out{color:var(--danger);}.bk-amt.zero{color:var(--muted);}',
      '.bk-tag{display:inline-block;font-size:10px;color:var(--text-2);background:var(--card-2);border:1px solid var(--line);border-radius:5px;padding:0 5px;margin:1px 2px 1px 0;}',
      '.bk-table-wrap{background:var(--card);border:1px solid var(--line);border-radius:12px;overflow:auto;box-shadow:var(--shadow-sm);}',
      '.bk-table{width:100%;border-collapse:collapse;font-size:12.5px;}',
      '.bk-table th{text-align:left;font-size:11px;color:var(--muted);font-weight:600;padding:9px 12px;border-bottom:1px solid var(--line);white-space:nowrap;background:var(--card-2);position:sticky;top:0;}',
      '.bk-table td{padding:8px 12px;border-bottom:1px solid var(--line);vertical-align:top;}',
      '.bk-table tr:last-child td{border-bottom:0;}',
      '.bk-table tr:hover td{background:var(--card-2);}',
      '.bk-table .bk-num{text-align:right;white-space:nowrap;}',
      '.bk-table .bk-nowrap{white-space:nowrap;}',
      '.bk-table .bk-muted{color:var(--muted);}',
      '.bk-empty{color:var(--muted);font-size:12.5px;padding:18px 0;text-align:center;}',
      '.bk-kpis{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px;}',
      '.bk-kpi{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;box-shadow:var(--shadow-sm);min-width:0;}',
      '.bk-kpi .k{font-size:11.5px;color:var(--muted);}',
      '.bk-kpi .v{font-size:18px;font-weight:700;margin-top:3px;font-variant-numeric:tabular-nums;overflow-wrap:anywhere;}',
      '.bk-kpi .v.in{color:var(--ok);}.bk-kpi .v.out{color:var(--danger);}',
      '.bk-kpi .s{font-size:11px;color:var(--muted);margin-top:2px;}',
      '.bk-filters{display:flex;gap:8px;flex-wrap:wrap;align-items:center;}',
      '.bk-filters select,.bk-filters input{font-size:12.5px;border:1px solid var(--line);border-radius:8px;padding:5px 9px;background:var(--card);color:var(--text);font-family:inherit;}',
      '.bk-filters select:focus,.bk-filters input:focus{outline:none;border-color:var(--accent);box-shadow:var(--ring);}',
      '.bk-bars{display:flex;flex-direction:column;gap:2px;}',
      '.bk-bar-row{display:grid;grid-template-columns:110px minmax(0,1fr) 120px;gap:8px;align-items:center;font-size:12px;padding:3px 0;}',
      '.bk-bar-row .lbl{color:var(--text-2);overflow:hidden;text-overflow:ellipsis;white-space:nowrap;}',
      '.bk-bar-row .track{height:8px;border-radius:99px;background:var(--card-2);overflow:hidden;}',
      '.bk-bar-row .fill{height:100%;border-radius:99px;}',
      '.bk-bar-row .fill.in{background:var(--ok);}.bk-bar-row .fill.out{background:var(--danger);}',
      '.bk-bar-row .val{text-align:right;font-variant-numeric:tabular-nums;color:var(--text-2);}',
      '.bk-form{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:8px;}',
      '.bk-form label{display:flex;flex-direction:column;gap:4px;font-size:11.5px;color:var(--muted);min-width:0;}',
      '.bk-form input,.bk-form select,.bk-form textarea{font-size:12.5px;border:1px solid var(--line);border-radius:8px;padding:6px 9px;background:var(--card);color:var(--text);font-family:inherit;width:100%;}',
      '.bk-form textarea{min-height:48px;resize:vertical;}',
      '.bk-form input:focus,.bk-form select:focus,.bk-form textarea:focus{outline:none;border-color:var(--accent);box-shadow:var(--ring);}',
      '.bk-form .full{grid-column:1/-1;}',
      '.bk-kv{display:grid;grid-template-columns:96px minmax(0,1fr);gap:4px 10px;font-size:12.5px;}',
      '.bk-kv .k{color:var(--muted);}.bk-kv .v{overflow-wrap:anywhere;}',
      '.bk-note{font-size:12px;color:var(--muted);line-height:1.6;margin-bottom:8px;}',
      '.bk-detail-head{display:flex;align-items:center;gap:10px;flex-wrap:wrap;}',
      '.bk-detail-head .nm{font-size:15px;font-weight:650;}',
      '.bk-detail-head .sp{margin-left:auto;display:flex;gap:6px;}',
      '.bk-modal{position:fixed;inset:0;background:rgba(20,16,32,.45);display:flex;align-items:center;justify-content:center;z-index:60;padding:16px;}',
      '.bk-sheet{background:var(--card);border:1px solid var(--line);border-radius:14px;box-shadow:var(--shadow-lg);width:100%;max-width:480px;max-height:90vh;overflow:auto;padding:16px;display:flex;flex-direction:column;gap:12px;}',
      '.bk-sheet-head{display:flex;align-items:center;justify-content:space-between;gap:8px;}',
      '.bk-sheet-head strong{font-size:14px;}',
      '.bk-sheet-actions{display:flex;gap:8px;justify-content:flex-end;}',
      '.bk-toast{position:fixed;right:22px;bottom:22px;z-index:70;background:var(--card);border:1px solid var(--line);border-radius:10px;box-shadow:var(--shadow-lg);padding:10px 14px;font-size:12.5px;max-width:320px;}',
      '.bk-toast.ok{border-color:var(--ok);}.bk-toast.bad{border-color:var(--danger);}',
      '.bank-adv{margin-top:4px;}',
      '.bank-adv>summary{cursor:pointer;font-size:12.5px;color:var(--muted);padding:8px 2px;}',
      '@media (max-width:640px){.bk-bar-row{grid-template-columns:90px minmax(0,1fr) 96px;}}'
    ].join('');
    document.head.appendChild(s);
  }

  function buildShell(host){
    host.innerHTML='';
    var wrap=document.createElement('div');
    wrap.className='bk';
    var bar=document.createElement('div');
    bar.className='bk-bar';
    bar.innerHTML='<div class="bk-nav" id="bk-nav"></div>'
      +'<div class="bk-meta"><span id="bk-status"></span>'
      +'<button class="bk-btn" id="bk-refresh" type="button">刷新</button></div>';
    wrap.appendChild(bar);
    var err=document.createElement('div');
    err.className='bk-err';err.id='bk-err';err.hidden=true;
    wrap.appendChild(err);
    VIEWS.forEach(function(v){
      var d=document.createElement('div');
      d.className='bk-view';d.id='bk-v-'+v[0];
      if(v[0]!==st.view)d.hidden=true;
      wrap.appendChild(d);
    });
    host.appendChild(wrap);
    g('bk-nav').addEventListener('click',function(e){
      var b=e.target.closest('button[data-v]');
      if(b)showView(b.getAttribute('data-v'));
    });
    g('bk-refresh').addEventListener('click',function(){reloadAll();});
    /* 事件委托挂 document：模态框挂在 body 上（host 之外），需同时覆盖面板内
       按钮与模态框按钮；closest 限定只处理银行面板 / 银行模态的点击。 */
    document.addEventListener('click',function(e){
      var t=e.target;
      if(!t.closest)return;
      if(!t.closest('#bank-module')&&!t.closest('#bk-modal'))return;
      if(t.closest('[data-close]')){closeModal();return;}
      var act=t.closest('[data-act]');
      if(act){
        var kind=act.getAttribute('data-act');
        var aid=act.getAttribute('data-id');
        if(kind==='newaccount')formNewAccount();
        else if(kind==='newtransfer')formTransfer();
        else if(kind==='account')submitNewAccount();
        else if(kind==='tx')submitRecordTx();
        else if(kind==='transfer')submitTransfer();
        else if(kind==='budget')submitBudget();
        else if(kind==='editbudget')submitEditBudget(aid);
        else if(kind==='creditline')formNewCreditLine();
        else if(kind==='editcreditline')formEditCreditLine(aid);
        else if(kind==='submitcreditline')submitCreditLine(aid);
        else if(kind==='loan')formNewLoan();
        else if(kind==='submitloan')submitNewLoan();
        else if(kind==='submitapprove')submitApprove(aid);
        else if(kind==='submitreject')submitReject(aid);
        else if(kind==='submitrepay')submitRepay(aid);
        else if(kind==='submitsettle')submitSettle(aid);
        return;
      }
      var loanact=t.closest('[data-loanact]');
      if(loanact){
        loanAction(loanact.getAttribute('data-loanact'),loanact.getAttribute('data-id'));
        return;
      }
      var editcl=t.closest('[data-editcl]');
      if(editcl){formEditCreditLine(editcl.getAttribute('data-editcl'));return;}
      var openLoan=t.closest('[data-loan]');
      if(openLoan){openLoanDetail(openLoan.getAttribute('data-loan'));return;}
      var rev=t.closest('[data-rev]');
      if(rev){
        var id=rev.getAttribute('data-rev');
        var pool=st.tx.items;
        var found=null;
        for(var i=0;i<pool.length;i++){if(pool[i].id===id){found=pool[i];break;}}
        var rp=(st.recent&&st.recent.items)||[];
        if(!found){for(var j=0;j<rp.length;j++){if(rp[j].id===id){found=rp[j];break;}}}
        if(found)formRecordTx(found.account_id,found);
        return;
      }
      var rec=t.closest('[data-rec]');
      if(rec){formRecordTx(rec.getAttribute('data-rec'));return;}
      var openAcct=t.closest('[data-acct]');
      if(openAcct){openDetail(openAcct.getAttribute('data-acct'));return;}
      var stBtn=t.closest('[data-status]');
      if(stBtn){setStatus(stBtn.getAttribute('data-id'),stBtn.getAttribute('data-status'));return;}
      var eb=t.closest('[data-eb]');
      if(eb){
        var bid=eb.getAttribute('data-eb');
        var b=findBudget(bid);
        if(b)formEditBudget(b);
        return;
      }
    });
  }

  function paintBar(){
    var nav=g('bk-nav');
    if(nav){
      nav.innerHTML=VIEWS.map(function(v){
        return '<button type="button" data-v="'+v[0]+'"'+(st.view===v[0]?' class="on"':'')+'>'+v[1]+'</button>';
      }).join('');
    }
    var stEl=g('bk-status');
    if(stEl){
      var busy=Object.keys(st.loading).length>0;
      if(busy)stEl.textContent='加载中…';
      else if(st.error)stEl.textContent='加载失败';
      else stEl.textContent=(st.loadedAt?('已更新 '+new Date(st.loadedAt).toTimeString().slice(0,8)):'未加载');
    }
    var btn=g('bk-refresh');
    if(btn)btn.disabled=Object.keys(st.loading).length>0;
    var err=g('bk-err');
    if(err){
      err.hidden=!st.error;
      err.textContent=st.error?('银行模块数据加载失败：'+st.error+'（确认工具栏 Bearer token / owner_entity_id，或点「刷新」重试）'):'';
    }
  }

  function showView(name){
    st.view=name;
    VIEWS.forEach(function(v){
      var d=g('bk-v-'+v[0]);
      if(d)d.hidden=(v[0]!==name);
    });
    render();
  }

  function render(){
    var name=st.view;
    var box=g('bk-v-'+name);
    if(!box)return;
    if(st.rendered[name]){paintBar();return;}
    st.rendered[name]=true;
    var fn={accounts:vAccounts,tx:vTx,summary:vSummary,statement:vStatement,budgets:vBudgets,credit:vCredit,recon:vRecon}[name]||vAccounts;
    try{fn(box);}catch(e){
      box.innerHTML=cardHtml('<div class="bk-empty">渲染出错：'+esc(String((e&&e.message)||e))+'</div>');
    }
    paintBar();
  }

  function invalidate(){st.rendered={};render();}
  function reloadAll(){
    st.accounts=null;st.acctMap={};st.selected=null;st.detail=null;st.detailId=null;st.balance=null;st.recent=null;
    st.summary=null;st.statement=null;st.budgets=null;
    st.creditLines=null;st.loans=null;st.loanDetail=null;st.recon=null;
    st.tx={items:[],count:0,offset:0,acct:st.tx.acct,type:st.tx.type,tag:st.tx.tag,from:st.tx.from,to:st.tx.to};
    st.error='';st.loadedAt=0;
    invalidate();
  }

  function findBudget(id){
    if(!st.budgets)return null;
    var items=st.budgets.items||[];
    for(var i=0;i<items.length;i++){if(items[i].id===id)return items[i];}
    return null;
  }

  function bars(map,currency,labelMap){
    var entries=Object.keys(map||{}).map(function(k){return [k,map[k]];}).filter(function(e){return e[1]!==0;});
    if(!entries.length)return '<div class="bk-empty">暂无数据</div>';
    var max=1;
    entries.forEach(function(e){max=Math.max(max,Math.abs(e[1]));});
    entries.sort(function(a,b){return Math.abs(b[1])-Math.abs(a[1]);});
    return '<div class="bk-bars">'+entries.map(function(e){
      var k=e[0],v=e[1];
      var pct=Math.round(Math.abs(v)/max*100);
      var cls=v>0?'in':'out';
      var lbl=(labelMap&&labelMap[k])?labelMap[k]:k;
      return '<div class="bk-bar-row"><span class="lbl" title="'+esc(k)+'">'+esc(lbl)+'</span>'
        +'<span class="track"><span class="fill '+cls+'" style="width:'+pct+'%"></span></span>'
        +'<span class="val">'+signed(v,currency)+'</span></div>';
    }).join('')+'</div>';
  }

  /* ---- 视图：账户 ---- */
  function vAccounts(box){
    if(st.selected){vAccountDetail(box);return;}
    /* 错误优先于重试：accounts 从未加载成功时直接报错卡，
       避免 catch→invalidate→重渲染 的静默重试循环。 */
    if(st.error&&!st.accounts){box.innerHTML=errCard();return;}
    if(!st.accounts&&!st.loading.accounts){
      box.innerHTML=loadingCard();
      ensureAccounts().then(function(){invalidate();}).catch(function(){invalidate();});
      return;
    }
    var head=cardHtml('<div class="bk-detail-head"><h3 style="margin:0">账户<span class="hint">点击卡片看详情 / 余额 / 流水</span></h3>'
      +'<div class="sp"><button class="bk-btn" data-act="transfer" type="button">转账</button>'
      +'<button class="bk-btn pri" data-act="account" type="button">＋ 新建账户</button></div></div>');
    if(!st.accounts.length){
      box.innerHTML=head+cardHtml('<div class="bk-empty">暂无账户。点「＋ 新建账户」创建，或检查工具栏 owner_entity_id / token。</div>');
      return;
    }
    var cards=st.accounts.map(function(a){
      var stCls=a.status==='ACTIVE'?'ok':(a.status==='FROZEN'?'warn':'mut');
      return '<div class="bk-acct" data-acct="'+esc(a.id)+'">'
        +'<div class="top"><span class="nm">'+esc(a.account_name)+'</span><span class="inst">'+esc(a.institution||'—')+'</span></div>'
        +'<div class="bal">'+money(a.balance_cents,a.currency)+'</div>'
        +'<div class="meta"><span class="bk-badge type">'+esc(zh(ACCOUNT_TYPES,a.account_type))+'</span>'
        +'<span class="bk-badge '+stCls+'">'+esc(zh(ACCOUNT_STATUSES,a.status))+'</span>'
        +'<span class="inst">'+esc(a.currency)+(a.opened_on?(' · 开户 '+esc(a.opened_on)):'')+'</span></div>'
        +'<div class="acts"><button class="bk-btn sm" data-acct="'+esc(a.id)+'" type="button">详情</button>'
        +'<button class="bk-btn sm" data-rec="'+esc(a.id)+'" type="button">记一笔</button></div>'
        +'</div>';
    }).join('');
    /* V2：账户视图顶部 KPI 格（账户数 / 状态分布 / 分币种余额）——数据同源 st.accounts，只读展示 */
    var byCcy={},kAct=0,kFro=0,kClo=0;
    st.accounts.forEach(function(a){
      var c=a.currency||'CNY';
      byCcy[c]=(byCcy[c]||0)+(a.balance_cents||0);
      if(a.status==='ACTIVE')kAct++;else if(a.status==='FROZEN')kFro++;else kClo++;
    });
    var kpiHtml='<div class="bk-kpis" style="margin-bottom:12px">'
      +'<div class="bk-kpi"><div class="k">账户总数</div><div class="v">'+st.accounts.length+'</div>'
      +'<div class="s">正常 '+kAct+' · 冻结 '+kFro+' · 关闭 '+kClo+'</div></div>'
      +Object.keys(byCcy).slice(0,3).map(function(c){
        return '<div class="bk-kpi"><div class="k">余额 · '+esc(c)+'</div><div class="v">'+money(byCcy[c],c)+'</div></div>';
      }).join('')
      +'</div>';
    box.innerHTML=head+kpiHtml+'<div class="bk-grid">'+cards+'</div>';
  }

  var detailSeq=0;
  function openDetail(id){
    st.selected=id;st.detail=null;st.balance=null;st.recent=null;st.detailId=null;
    st.rendered={};
    render();
  }

  /* 详情加载用序号令牌防竞态：快速切换账户时丢弃旧请求的响应。 */
  function vAccountDetail(box){
    var id=st.selected;
    if(st.detailId===id&&st.detail){paintDetail(box);return;}
    var seq=++detailSeq;
    box.innerHTML=loadingCard();
    Promise.all([
      api('GET','/v1/finance/accounts/'+id),
      api('GET','/v1/finance/accounts/'+id+'/balance'),
      api('GET','/v1/finance/transactions?account_id='+encodeURIComponent(id)+'&limit=10')
    ]).then(function(res){
      if(seq!==detailSeq)return;
      st.detail=res[0];st.detailId=id;st.balance=res[1];st.recent=res[2];
      st.loadedAt=Date.now();
      invalidate();
    }).catch(function(e){
      if(seq!==detailSeq)return;
      st.error=String((e&&e.message)||e);
      invalidate();
    });
  }

  function paintDetail(box){
    if(st.error&&!st.detail){box.innerHTML=errCard();return;}
    var a=st.detail,b=st.balance,r=(st.recent&&st.recent.items)||[];
    var stCls=a.status==='ACTIVE'?'ok':(a.status==='FROZEN'?'warn':'mut');
    var rows=r.map(function(t){return txRow(t,r,false);}).join('')
      ||'<tr><td colspan="8" class="bk-empty">暂无交易</td></tr>';
    var netCls=(b&&b.transaction_net_cents>=0)?'in':'out';
    box.innerHTML=
      '<div class="bk-detail-head"><button class="bk-btn" data-back type="button">← 账户列表</button>'
      +'<span class="nm">'+esc(a.account_name)+'</span>'
      +'<span class="bk-badge type">'+esc(zh(ACCOUNT_TYPES,a.account_type))+'</span>'
      +'<span class="bk-badge '+stCls+'">'+esc(zh(ACCOUNT_STATUSES,a.status))+'</span>'
      +'<div class="sp"><button class="bk-btn" data-act="transfer" type="button">转账</button>'
      +'<button class="bk-btn pri" data-rec="'+esc(a.id)+'" type="button">记一笔</button>'
      +(a.status==='FROZEN'
        ?'<button class="bk-btn" data-status="ACTIVE" data-id="'+esc(a.id)+'" type="button">解冻</button>'
        :'<button class="bk-btn" data-status="FROZEN" data-id="'+esc(a.id)+'" type="button">冻结</button>')
      +'</div></div>'
      +'<div class="bk-kpis">'
      +'<div class="bk-kpi"><div class="k">存储余额</div><div class="v">'+money(b?b.balance_cents:a.balance_cents,b?b.currency:a.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">账本净额</div><div class="v '+netCls+'">'+(b?signed(b.transaction_net_cents,b.currency):'—')+'</div><div class="s">收支流水推算</div></div>'
      +'<div class="bk-kpi"><div class="k">交易笔数</div><div class="v">'+(b?b.transaction_count:0)+'</div></div>'
      +'</div>'
      +'<div class="bk-card"><h3>账户信息</h3><div class="bk-kv">'
      +kv('机构',a.institution||'—')+kv('币种',a.currency)+kv('开户日',a.opened_on||'—')
      +kv('分区',a.partition)+kv('可见性',a.visibility)+kv('确认',a.verification)
      +kv('可变性',a.mutability)+kv('现实模式',a.reality_mode)
      +kv('来源',a.source_type+(a.source_ref?(' · '+a.source_ref):''))
      +kv('创建',fmtTs(a.created_at))+kv('更新',fmtTs(a.updated_at))
      +'</div></div>'
      +'<div class="bk-card"><h3>最近交易<span class="hint">只追加账本 · 冲销以追加实现</span></h3>'
      +'<div class="bk-table-wrap"><table class="bk-table">'+txTableHead(false)+'<tbody>'+rows+'</tbody></table></div></div>';
    var back=box.querySelector('[data-back]');
    if(back)back.addEventListener('click',function(){st.selected=null;st.rendered={};render();});
  }
  function kv(k,v){return '<div class="k">'+esc(k)+'</div><div class="v">'+esc(v)+'</div>';}

  /* ---- 视图：交易流水 ---- */
  function vTx(box){
    if(st.error&&!st.accounts){box.innerHTML=errCard();return;}
    if(!st.accounts&&!st.loading.accounts){
      box.innerHTML=loadingCard();
      ensureAccounts().then(function(){invalidate();}).catch(function(){invalidate();});
      return;
    }
    var acctOpts='<option value="">全部账户</option>'+st.accounts.map(function(a){
      return '<option value="'+esc(a.id)+'"'+(a.id===st.tx.acct?' selected':'')+'>'+esc(a.account_name)+'</option>';
    }).join('');
    var typeOpts='<option value="">全部类型</option>'+Object.keys(TX_TYPES).map(function(k){
      return '<option value="'+k+'"'+(k===st.tx.type?' selected':'')+'>'+TX_TYPES[k]+'</option>';
    }).join('');
    box.innerHTML=
      '<div class="bk-card"><div class="bk-filters">'
      +'<select id="bk-tf-acct">'+acctOpts+'</select>'
      +'<select id="bk-tf-type">'+typeOpts+'</select>'
      +'<input id="bk-tf-tag" placeholder="标签" value="'+esc(st.tx.tag)+'"/>'
      +'<input id="bk-tf-from" type="date" value="'+esc(st.tx.from)+'" title="从"/>'
      +'<input id="bk-tf-to" type="date" value="'+esc(st.tx.to)+'" title="至"/>'
      +'<button class="bk-btn pri" id="bk-tf-go" type="button">查询</button>'
      +'<button class="bk-btn" id="bk-tf-reset" type="button">重置</button>'
      +'<span class="bk-meta" id="bk-tf-count"></span>'
      +'</div></div>'
      +'<div id="bk-tx-box"></div>';
    g('bk-tf-go').addEventListener('click',function(){
      st.tx.acct=val('bk-tf-acct');st.tx.type=val('bk-tf-type');st.tx.tag=val('bk-tf-tag');
      st.tx.from=val('bk-tf-from');st.tx.to=val('bk-tf-to');
      loadTx(0);
    });
    g('bk-tf-reset').addEventListener('click',function(){
      st.tx={items:[],count:0,offset:0,acct:'',type:'',tag:'',from:'',to:''};
      st.rendered={};render();
    });
    var txBox=g('bk-tx-box');
    if(!st.tx.items.length&&st.tx.offset===0){
      txBox.innerHTML=loadingCard();
      loadTx(0);
    }else{
      paintTx(txBox);
    }
  }

  function loadTx(offset){
    var qs=[];
    if(st.tx.acct)qs.push('account_id='+encodeURIComponent(st.tx.acct));
    if(st.tx.type)qs.push('transaction_type='+encodeURIComponent(st.tx.type));
    if(st.tx.tag)qs.push('tag='+encodeURIComponent(st.tx.tag));
    if(st.tx.from)qs.push('time_from='+encodeURIComponent(new Date(st.tx.from+'T00:00:00').toISOString()));
    if(st.tx.to)qs.push('time_to='+encodeURIComponent(new Date(st.tx.to+'T23:59:59').toISOString()));
    qs.push('limit=30');qs.push('offset='+offset);
    var box=g('bk-tx-box');
    if(box&&offset===0)box.innerHTML=loadingCard();
    api('GET','/v1/finance/transactions?'+qs.join('&')).then(function(d){
      st.tx.items=offset?st.tx.items.concat(d.items||[]):(d.items||[]);
      st.tx.count=d.count||0;
      st.tx.offset=offset+st.tx.items.length;
      st.loadedAt=Date.now();
      paintTx(g('bk-tx-box'));
      paintBar();
    }).catch(function(e){
      st.error=String((e&&e.message)||e);
      if(box)box.innerHTML=errCard();
      paintBar();
    });
  }

  function paintTx(box){
    if(!box)return;
    if(!st.tx.items.length){
      box.innerHTML=cardHtml('<div class="bk-empty">没有匹配的交易。调整筛选条件后点「查询」。</div>');
      return;
    }
    var rows=st.tx.items.map(function(t){return txRow(t,st.tx.items,true);}).join('');
    var more=st.tx.items.length<st.tx.count
      ?'<div style="padding:10px;text-align:center"><button class="bk-btn" id="bk-tx-more" type="button">加载更多（剩余 '+(st.tx.count-st.tx.items.length)+' 笔）</button></div>'
      :'';
    box.innerHTML='<div class="bk-table-wrap"><table class="bk-table">'+txTableHead(true)+'<tbody>'+rows+'</tbody></table></div>'+more;
    var cnt=g('bk-tf-count');
    if(cnt)cnt.textContent='共 '+st.tx.count+' 笔 · 已显示 '+st.tx.items.length;
    var moreBtn=g('bk-tx-more');
    if(moreBtn)moreBtn.addEventListener('click',function(){loadTx(st.tx.offset);});
  }

  /* ---- 视图：收支汇总 ---- */
  function vSummary(box){
    box.innerHTML=
      '<div class="bk-card"><div class="bk-filters">'
      +'<span class="bk-note" style="margin:0">owner：'+esc(owner()||'（未设置）')+'</span>'
      +'<input id="bk-sum-from" type="date" value="'+esc(st.sumFrom)+'" title="从"/>'
      +'<input id="bk-sum-to" type="date" value="'+esc(st.sumTo)+'" title="至"/>'
      +'<button class="bk-btn pri" id="bk-sum-go" type="button">查询</button>'
      +'</div></div>'
      +'<div id="bk-sum-box"></div>';
    g('bk-sum-go').addEventListener('click',function(){
      st.sumFrom=val('bk-sum-from');st.sumTo=val('bk-sum-to');
      st.summary=null;st.rendered={};
      loadSummary();
    });
    var sumBox=g('bk-sum-box');
    if(!st.summary){sumBox.innerHTML=loadingCard();loadSummary();}
    else paintSummary(sumBox);
  }

  function loadSummary(){
    var qs=owner()?ownerQs():'';
    if(st.sumFrom)qs+=(qs?'&':'?')+'time_from='+encodeURIComponent(new Date(st.sumFrom+'T00:00:00').toISOString());
    if(st.sumTo)qs+=(qs?'&':'?')+'time_to='+encodeURIComponent(new Date(st.sumTo+'T23:59:59').toISOString());
    var box=g('bk-sum-box');
    if(box)box.innerHTML=loadingCard();
    api('GET','/v1/finance/summary'+qs).then(function(d){
      st.summary=d;st.loadedAt=Date.now();
      paintSummary(g('bk-sum-box'));
      paintBar();
    }).catch(function(e){
      st.error=String((e&&e.message)||e);
      if(box)box.innerHTML=errCard();
      paintBar();
    });
  }

  function paintSummary(box){
    if(!box)return;
    var d=st.summary;
    if(!d){box.innerHTML=cardHtml('<div class="bk-empty">暂无汇总数据</div>');return;}
    var acc=d.accounts||{},tx=d.transactions||{};
    var ccy=Object.keys(acc.balance_by_currency||{})[0]||'CNY';
    var balTotal=0;
    Object.keys(acc.balance_by_currency||{}).forEach(function(k){balTotal+=acc.balance_by_currency[k];});
    box.innerHTML=
      '<div class="bk-kpis">'
      +'<div class="bk-kpi"><div class="k">账户总数</div><div class="v">'+(acc.total||0)+'</div><div class="s">正常 '+(acc.active||0)+' · 冻结 '+(acc.frozen||0)+' · 关闭 '+(acc.closed||0)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">账户余额合计</div><div class="v">'+money(balTotal,ccy)+'</div><div class="s">按币种：'+esc(Object.keys(acc.balance_by_currency||{}).join(' / ')||'—')+'</div></div>'
      +'<div class="bk-kpi"><div class="k">总收入</div><div class="v in">'+money(tx.income_cents,ccy)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">总支出</div><div class="v out">'+money(tx.expense_cents,ccy)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">净额</div><div class="v '+((tx.net_cents||0)>=0?'in':'out')+'">'+signed(tx.net_cents||0,ccy)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">交易笔数</div><div class="v">'+(tx.count||0)+'</div></div>'
      +'</div>'
      +'<div class="bk-card"><h3>按类型<span class="hint"> signed 净额（含冲销）</span></h3>'+bars(tx.by_type,ccy,TX_TYPES)+'</div>'
      +'<div class="bk-card"><h3>按分类</h3>'+bars(tx.by_category,ccy,null)+'</div>';
  }

  /* ---- 视图：账单 ---- */
  function vStatement(box){
    if(st.error&&!st.accounts){box.innerHTML=errCard();return;}
    if(!st.accounts&&!st.loading.accounts){
      box.innerHTML=loadingCard();
      ensureAccounts().then(function(){invalidate();}).catch(function(){invalidate();});
      return;
    }
    var acctOpts='<option value="">选择账户…</option>'+st.accounts.map(function(a){
      return '<option value="'+esc(a.id)+'"'+(a.id===st.stAcct?' selected':'')+'>'+esc(a.account_name)+'</option>';
    }).join('');
    var groupOpts=[['month','按月'],['category','按分类'],['type','按类型']].map(function(g0){
      return '<option value="'+g0[0]+'"'+(g0[0]===st.stGroup?' selected':'')+'>'+g0[1]+'</option>';
    }).join('');
    box.innerHTML=
      '<div class="bk-card"><div class="bk-filters">'
      +'<select id="bk-st-acct">'+acctOpts+'</select>'
      +'<select id="bk-st-group">'+groupOpts+'</select>'
      +'<input id="bk-st-from" type="date" value="'+esc(st.stFrom)+'" title="从"/>'
      +'<input id="bk-st-to" type="date" value="'+esc(st.stTo)+'" title="至"/>'
      +'<button class="bk-btn pri" id="bk-st-go" type="button">生成账单</button>'
      +'</div></div>'
      +'<div id="bk-st-box"></div>';
    g('bk-st-go').addEventListener('click',function(){
      st.stAcct=val('bk-st-acct');st.stGroup=val('bk-st-group');
      st.stFrom=val('bk-st-from');st.stTo=val('bk-st-to');
      st.statement=null;
      loadStatement();
    });
    var stBox=g('bk-st-box');
    if(st.stAcct&&!st.statement){stBox.innerHTML=loadingCard();loadStatement();}
    else if(st.statement)paintStatement(stBox);
    else stBox.innerHTML=cardHtml('<div class="bk-empty">选择账户后点「生成账单」。</div>');
  }

  function loadStatement(){
    if(!st.stAcct){toast('请先选择账户',true);return;}
    var qs='?group_by='+encodeURIComponent(st.stGroup||'month');
    if(st.stFrom)qs+='&time_from='+encodeURIComponent(new Date(st.stFrom+'T00:00:00').toISOString());
    if(st.stTo)qs+='&time_to='+encodeURIComponent(new Date(st.stTo+'T23:59:59').toISOString());
    var box=g('bk-st-box');
    if(box)box.innerHTML=loadingCard();
    api('GET','/v1/finance/accounts/'+encodeURIComponent(st.stAcct)+'/statement'+qs).then(function(d){
      st.statement=d;st.loadedAt=Date.now();
      paintStatement(g('bk-st-box'));
      paintBar();
    }).catch(function(e){
      st.error=String((e&&e.message)||e);
      if(box)box.innerHTML=errCard();
      paintBar();
    });
  }

  function paintStatement(box){
    if(!box)return;
    var d=st.statement;
    if(!d){box.innerHTML=cardHtml('<div class="bk-empty">暂无账单数据</div>');return;}
    var groups=d.groups||[];
    var groupLabel={month:'月份',category:'分类',type:'类型'}[d.group_by]||'分组';
    var labelMap=d.group_by==='type'?TX_TYPES:null;
    var rows=groups.map(function(gr){
      var lbl=labelMap&&labelMap[gr.key]?labelMap[gr.key]:gr.key;
      return '<tr><td>'+esc(lbl)+'</td>'
        +'<td class="bk-num bk-amt in">'+money(gr.income_cents,d.currency)+'</td>'
        +'<td class="bk-num bk-amt out">'+money(gr.expense_cents,d.currency)+'</td>'
        +'<td class="bk-num">'+signed(gr.net_cents,d.currency)+'</td>'
        +'<td class="bk-num bk-muted">'+gr.count+'</td></tr>';
    }).join('')||'<tr><td colspan="5" class="bk-empty">该时间范围内没有交易</td></tr>';
    box.innerHTML=
      '<div class="bk-kpis">'
      +'<div class="bk-kpi"><div class="k">存储余额</div><div class="v">'+money(d.balance_cents,d.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">收入</div><div class="v in">'+money(d.income_cents,d.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">支出</div><div class="v out">'+money(d.expense_cents,d.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">净额</div><div class="v '+((d.net_cents||0)>=0?'in':'out')+'">'+signed(d.net_cents,d.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">交易笔数</div><div class="v">'+d.transaction_count+'</div></div>'
      +'</div>'
      +'<div class="bk-card"><h3>账单明细<span class="hint">按'+esc(groupLabel)+'分组</span></h3>'
      +'<div class="bk-table-wrap"><table class="bk-table"><thead><tr><th>'+esc(groupLabel)+'</th><th class="bk-num">收入</th><th class="bk-num">支出</th><th class="bk-num">净额</th><th class="bk-num">笔数</th></tr></thead><tbody>'+rows+'</tbody></table></div></div>';
  }

  /* ---- 视图：预算 ---- */
  function vBudgets(box){
    var periodOpts='<option value="">全部月份</option>';
    var now=new Date();
    for(var i=0;i<12;i++){
      var dt=new Date(now.getFullYear(),now.getMonth()-i,1);
      var p=dt.toISOString().slice(0,7);
      periodOpts+='<option value="'+p+'"'+(p===st.budPeriod?' selected':'')+'>'+p+'</option>';
    }
    var statusOpts='<option value="">全部状态</option>'+['ACTIVE','PAUSED','CLOSED'].map(function(k){
      return '<option value="'+k+'"'+(k===st.budStatus?' selected':'')+'>'+BUDGET_STATUSES[k]+'</option>';
    }).join('');
    box.innerHTML=
      '<div class="bk-card"><div class="bk-filters">'
      +'<span class="bk-note" style="margin:0">owner：'+esc(owner()||'（未设置）')+'</span>'
      +'<select id="bk-bu-period-f">'+periodOpts+'</select>'
      +'<select id="bk-bu-status-f">'+statusOpts+'</select>'
      +'<button class="bk-btn pri" id="bk-bu-new" type="button">＋ 新建预算</button>'
      +'<span class="bk-meta" id="bk-bu-count"></span>'
      +'</div></div>'
      +'<div id="bk-bu-box"></div>';
    g('bk-bu-new').addEventListener('click',formBudget);
    g('bk-bu-period-f').addEventListener('change',function(){st.budPeriod=val('bk-bu-period-f');st.budgets=null;loadBudgets();});
    g('bk-bu-status-f').addEventListener('change',function(){st.budStatus=val('bk-bu-status-f');st.budgets=null;loadBudgets();});
    if(!st.budgets&&!st.loading.budgets){
      g('bk-bu-box').innerHTML=loadingCard();
      loadBudgets();
    }else{
      paintBudgets(g('bk-bu-box'));
    }
  }

  function loadBudgets(){
    var qs=owner()?ownerQs():'';
    if(st.budPeriod)qs+=(qs?'&':'?')+'period='+encodeURIComponent(st.budPeriod);
    if(st.budStatus)qs+=(qs?'&':'?')+'status='+encodeURIComponent(st.budStatus);
    var box=g('bk-bu-box');
    if(box)box.innerHTML=loadingCard();
    api('GET','/v1/finance/budgets'+qs).then(function(d){
      st.budgets=d;st.loadedAt=Date.now();
      paintBudgets(g('bk-bu-box'));
      paintBar();
    }).catch(function(e){
      st.error=String((e&&e.message)||e);
      if(box)box.innerHTML=errCard();
      paintBar();
    });
  }

  function paintBudgets(box){
    if(!box)return;
    var d=st.budgets;
    if(!d){box.innerHTML=cardHtml('<div class="bk-empty">暂无预算数据</div>');return;}
    var items=d.items||[];
    var cnt=g('bk-bu-count');
    if(cnt)cnt.textContent='共 '+d.count+' 条';
    if(!items.length){
      box.innerHTML=cardHtml('<div class="bk-empty">该月份暂无预算。点「＋ 新建预算」设置分类 / 账户 / 总限额。</div>');
      return;
    }
    var cards=items.map(function(b){
      var usage=b.usage_pct;
      var alert=b.alert_level||'OK';
      var over=(alert==='EXCEEDED');
      var warn=(alert==='WARN');
      var pctW=usage==null?0:Math.min(100,Math.round(usage));
      var stCls=b.status==='ACTIVE'?'ok':(b.status==='PAUSED'?'warn':'mut');
      var scopeDesc=b.scope==='CATEGORY'?('分类 · '+esc(b.category||'—'))
        :(b.scope==='ACCOUNT'?('账户 · '+esc(acctName(b.account_id))):'总计');
      var alertBadge=over?'<span class="bk-badge bad">超支预警</span>'
        :(warn?'<span class="bk-badge warn">接近上限</span>':'');
      var fillCls=over?'out':(warn?'warn':'in');
      return '<div class="bk-card">'
        +'<div class="bk-detail-head"><strong>'+scopeDesc+'</strong>'
        +'<span class="bk-badge '+stCls+'">'+esc(zh(BUDGET_STATUSES,b.status))+'</span>'
        +'<span class="bk-badge mut">'+esc(b.period)+'</span>'
        +alertBadge
        +'<div class="sp"><button class="bk-btn sm" data-eb="'+esc(b.id)+'" type="button">编辑</button></div></div>'
        +'<div class="bk-kpis" style="margin-top:10px">'
        +'<div class="bk-kpi"><div class="k">限额</div><div class="v">'+money(b.limit_cents,b.currency)+'</div></div>'
        +'<div class="bk-kpi"><div class="k">已用</div><div class="v out">'+money(b.spent_cents,b.currency)+'</div></div>'
        +'<div class="bk-kpi"><div class="k">剩余</div><div class="v '+((b.remaining_cents||0)>=0?'in':'out')+'">'+money(b.remaining_cents,b.currency)+'</div></div>'
        +'<div class="bk-kpi"><div class="k">使用率</div><div class="v">'+(usage==null?'—':usage+'%')+'</div></div>'
        +'</div>'
        +'<div class="bk-bar-row" style="margin-top:8px"><span class="lbl"></span>'
        +'<span class="track"><span class="fill '+fillCls+'" style="width:'+pctW+'%"></span></span>'
        +'<span class="val">'+(usage==null?'—':usage+'%')+'</span></div>'
        +(b.note?('<div class="bk-note" style="margin-top:6px">'+esc(b.note)+'</div>'):'')
        +'</div>';
    }).join('');
    box.innerHTML='<div class="bk-grid">'+cards+'</div>';
  }

  /* ---- 视图：信贷（授信额度 + 贷款全生命周期，062/063） ---- */
  function ensureCreditLines(){
    if(st.creditLines)return Promise.resolve(st.creditLines);
    return ensure('creditLines','/v1/finance/credit-lines'+(owner()?ownerQs():'?limit=200'));
  }
  function ensureLoans(){
    if(st.loans)return Promise.resolve(st.loans);
    return ensure('loans','/v1/finance/loans'+(owner()?ownerQs():'?limit=200'));
  }
  function findLoan(id){
    if(!st.loans)return null;
    var items=st.loans.items||[];
    for(var i=0;i<items.length;i++){if(items[i].id===id)return items[i];}
    return null;
  }
  function findCreditLine(id){
    if(!st.creditLines)return null;
    var items=st.creditLines.items||[];
    for(var i=0;i<items.length;i++){if(items[i].id===id)return items[i];}
    return null;
  }
  /* 写操作（授信/贷款）后：清空两类缓存并整块重画；贷款详情打开时保持详情。 */
  function afterLoanChange(){
    st.loans=null;st.creditLines=null;st.rendered={};
    render();
  }

  function loanActionsHtml(l){
    var acts=[];
    if(l.status==='APPLIED'||l.status==='UNDER_REVIEW'){
      acts.push('<button class="bk-btn sm" data-loanact="approve" data-id="'+esc(l.id)+'" type="button">审批</button>');
      acts.push('<button class="bk-btn sm" data-loanact="reject" data-id="'+esc(l.id)+'" type="button">拒绝</button>');
    }
    if(l.status==='APPROVED'){
      acts.push('<button class="bk-btn sm pri" data-loanact="disburse" data-id="'+esc(l.id)+'" type="button">放款</button>');
    }
    if(l.status==='DISBURSED'||l.status==='REPAYING'){
      acts.push('<button class="bk-btn sm" data-loanact="repay" data-id="'+esc(l.id)+'" type="button">还款</button>');
      acts.push('<button class="bk-btn sm" data-loanact="accrue" data-id="'+esc(l.id)+'" type="button">计息</button>');
      acts.push('<button class="bk-btn sm" data-loanact="default" data-id="'+esc(l.id)+'" type="button">违约</button>');
      acts.push('<button class="bk-btn sm" data-loanact="settle" data-id="'+esc(l.id)+'" type="button">结清</button>');
    }
    if(l.status==='DEFAULTED'){
      acts.push('<button class="bk-btn sm" data-loanact="accrue" data-id="'+esc(l.id)+'" type="button">计息</button>');
      acts.push('<button class="bk-btn sm" data-loanact="settle" data-id="'+esc(l.id)+'" type="button">结清/核销</button>');
    }
    return acts.join('');
  }

  function vCredit(box){
    if(st.error&&!st.creditLines&&!st.loans){box.innerHTML=errCard();return;}
    if(!st.creditLines||!st.loans){
      if(st.loading.creditLines||st.loading.loans){box.innerHTML=loadingCard();return;}
      box.innerHTML=loadingCard();
      Promise.all([ensureCreditLines(),ensureLoans()]).then(function(){invalidate();})
        .catch(function(){invalidate();});
      return;
    }
    if(st.loanDetail){vLoanDetail(box);return;}
    var lines=st.creditLines.items||[];
    var loans=st.loans.items||[];
    var shown=st.loanFilter?loans.filter(function(l){return l.status===st.loanFilter;}):loans;
    var head=cardHtml('<div class="bk-detail-head"><h3 style="margin:0">信贷 · 贷款<span class="hint">授信额度 → 申请 → 审批 → 放款 → 还款 → 结清；放款占用额度、还款/结清释放，超额审批拦截</span></h3>'
      +'<div class="sp"><button class="bk-btn" data-act="creditline" type="button">＋ 新建授信</button>'
      +'<button class="bk-btn pri" data-act="loan" type="button">＋ 新建贷款申请</button></div></div>');
    var linesHtml;
    if(!lines.length){
      linesHtml=cardHtml('<div class="bk-empty">暂无授信额度。点「＋ 新建授信」给借款方设总限额（放款占用 / 还款释放 / 超额拦截）。</div>');
    }else{
      linesHtml='<div class="bk-grid">'+lines.map(function(cl){
        var stCls=cl.status==='ACTIVE'?'ok':(cl.status==='FROZEN'?'warn':'mut');
        var usedPct=cl.limit_cents>0?Math.min(100,Math.round(cl.used_cents/cl.limit_cents*100)):0;
        var fillCls=usedPct>=90?'out':(usedPct>=70?'warn':'in');
        return '<div class="bk-card">'
          +'<div class="bk-detail-head"><strong>'+esc(cl.line_name)+'</strong>'
          +'<span class="bk-badge '+stCls+'">'+esc(zh(CREDIT_LINE_STATUSES,cl.status))+'</span>'
          +'<div class="sp"><button class="bk-btn sm" data-editcl="'+esc(cl.id)+'" type="button">编辑</button></div></div>'
          +'<div class="bk-kpis" style="margin-top:10px">'
          +'<div class="bk-kpi"><div class="k">额度</div><div class="v">'+money(cl.limit_cents,cl.currency)+'</div></div>'
          +'<div class="bk-kpi"><div class="k">已用</div><div class="v '+(cl.used_cents>0?'out':'')+'">'+money(cl.used_cents,cl.currency)+'</div></div>'
          +'<div class="bk-kpi"><div class="k">可用</div><div class="v in">'+money(cl.available_cents,cl.currency)+'</div></div>'
          +'</div>'
          +'<div class="bk-bar-row" style="margin-top:8px"><span class="lbl">占用率</span>'
          +'<span class="track"><span class="fill '+fillCls+'" style="width:'+usedPct+'%"></span></span>'
          +'<span class="val">'+usedPct+'%</span></div>'
          +(cl.expires_on?('<div class="bk-note" style="margin-top:6px">到期：'+esc(cl.expires_on)+'</div>'):'')
          +(cl.note?('<div class="bk-note" style="margin-top:4px">'+esc(cl.note)+'</div>'):'')
          +'</div>';
      }).join('')+'</div>';
    }
    var filterOpts='<option value="">全部状态</option>'+Object.keys(LOAN_STATUSES).map(function(k){
      return '<option value="'+k+'"'+(st.loanFilter===k?' selected':'')+'>'+LOAN_STATUSES[k]+'</option>';}).join('');
    var rows=shown.map(function(l){
      var stCls=LOAN_STATUS_CLS[l.status]||'mut';
      var cl=l.credit_line_id?findCreditLine(l.credit_line_id):null;
      return '<tr>'
        +'<td><a href="javascript:void(0)" data-loan="'+esc(l.id)+'" style="color:var(--accent);text-decoration:none;font-weight:600">'+esc(l.loan_name)+'</a>'
        +'<div class="bk-muted" style="font-size:11px">'+esc(zh(LOAN_TYPES,l.loan_type))+(cl?(' · '+esc(cl.line_name)):'')+'</div></td>'
        +'<td><span class="bk-badge '+stCls+'">'+esc(zh(LOAN_STATUSES,l.status))+'</span></td>'
        +'<td class="bk-num">'+money(l.principal_cents,l.currency)+'</td>'
        +'<td class="bk-num">'+(l.approved_cents?money(l.approved_cents,l.currency):'—')+'</td>'
        +'<td class="bk-num">'+(l.outstanding_principal_cents?money(l.outstanding_principal_cents,l.currency):'—')+'</td>'
        +'<td class="bk-num">'+(l.outstanding_interest_cents?money(l.outstanding_interest_cents,l.currency):'—')+'</td>'
        +'<td class="bk-num bk-muted">'+(l.interest_rate_bp?(l.interest_rate_bp/100)+'%':'—')+'</td>'
        +'<td class="bk-nowrap">'+loanActionsHtml(l)+'</td>'
        +'</tr>';
    }).join('');
    var loansHtml=cardHtml('<div class="bk-filters" style="margin-bottom:10px">'
      +'<span class="bk-note" style="margin:0">贷款</span>'
      +'<select id="bk-loan-status-f">'+filterOpts+'</select>'
      +'<span class="bk-meta">显示 '+shown.length+' / '+loans.length+' 笔</span></div>'
      +(shown.length
        ?('<div class="bk-table-wrap"><table class="bk-table"><thead><tr>'
          +'<th>贷款</th><th>状态</th><th class="bk-num">本金</th><th class="bk-num">核准</th>'
          +'<th class="bk-num">未结本金</th><th class="bk-num">未结利息</th><th class="bk-num">利率</th><th>操作</th>'
          +'</tr></thead><tbody>'+rows+'</tbody></table></div>')
        :'<div class="bk-empty">'+(loans.length?'该状态下暂无贷款。':'暂无贷款。点「＋ 新建贷款申请」走 申请→审批→放款→还款→结清 全流程。')+'</div>'));
    box.innerHTML=head+linesHtml+'<div style="margin-top:12px">'+loansHtml+'</div>';
    var f=g('bk-loan-status-f');
    if(f)f.addEventListener('change',function(){st.loanFilter=val('bk-loan-status-f');invalidate();});
  }

  function openLoanDetail(id){
    st.loanDetail=id;
    st.rendered={};
    render();
  }

  function vLoanDetail(box){
    var l=findLoan(st.loanDetail);
    if(!l){st.loanDetail=null;invalidate();return;}
    var stCls=LOAN_STATUS_CLS[l.status]||'mut';
    var cl=l.credit_line_id?findCreditLine(l.credit_line_id):null;
    box.innerHTML=cardHtml('<div class="bk-detail-head">'
      +'<button class="bk-btn sm" id="bk-loan-back" type="button">← 返回</button>'
      +'<span class="nm" style="margin-left:8px">'+esc(l.loan_name)+'</span>'
      +'<span class="bk-badge '+stCls+'">'+esc(zh(LOAN_STATUSES,l.status))+'</span>'
      +'<div class="sp">'+loanActionsHtml(l)+'</div></div>'
      +'<div class="bk-kpis" style="margin-top:10px">'
      +'<div class="bk-kpi"><div class="k">本金</div><div class="v">'+money(l.principal_cents,l.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">核准额</div><div class="v">'+(l.approved_cents?money(l.approved_cents,l.currency):'—')+'</div></div>'
      +'<div class="bk-kpi"><div class="k">未结本金</div><div class="v '+(l.outstanding_principal_cents>0?'out':'')+'">'+money(l.outstanding_principal_cents,l.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">未结利息</div><div class="v">'+money(l.outstanding_interest_cents,l.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">已还本金</div><div class="v in">'+money(l.total_repaid_cents,l.currency)+'</div></div>'
      +'<div class="bk-kpi"><div class="k">已还利息</div><div class="v">'+money(l.total_interest_paid_cents,l.currency)+'</div></div>'
      +'</div>'
      +'<div class="bk-card" style="margin-top:10px"><h3>贷款信息</h3><div class="bk-kv">'
      +kv('类型',zh(LOAN_TYPES,l.loan_type))
      +kv('年利率',l.interest_rate_bp?((l.interest_rate_bp/100)+'%（'+l.interest_rate_bp+'bp）'):'—')
      +kv('期限',l.term_months?(l.term_months+' 个月'):'—')
      +kv('授信额度',cl?cl.line_name:(l.credit_line_id?shortId(l.credit_line_id):'未挂'))
      +kv('放款账户',l.disbursement_account_id?acctName(l.disbursement_account_id):'未设')
      +kv('还款账户',l.repayment_account_id?acctName(l.repayment_account_id):'未设')
      +kv('质押应收',money(l.pledged_receivables_cents,l.currency))
      +kv('担保/质押',l.collateral_description||'—')
      +kv('申请时间',fmtTs(l.applied_at))
      +kv('审批时间',fmtTs(l.decided_at))
      +kv('放款时间',fmtTs(l.disbursed_at))
      +kv('结清时间',fmtTs(l.settled_at))
      +kv('备注',l.note||'—')
      +'</div>'
      +(l.decision_note?('<div class="bk-note" style="margin-top:8px">决定备注：'+esc(l.decision_note)+'</div>'):'')
      +'</div>'
      +'<div class="bk-card" style="margin-top:10px"><h3>该贷款账本流水<span class="hint">放款/还款落账（LOAN_DISBURSE / LOAN_REPAYMENT）</span></h3>'
      +'<div id="bk-loan-tx"><div class="bk-empty">加载中…</div></div></div>');
    var back=g('bk-loan-back');
    if(back)back.addEventListener('click',function(){st.loanDetail=null;st.rendered={};render();});
    api('GET','/v1/finance/transactions?loan_id='+encodeURIComponent(l.id)+'&limit=20').then(function(d){
      var txBox=g('bk-loan-tx');
      if(!txBox)return;
      var items=d.items||[];
      if(!items.length){
        txBox.innerHTML='<div class="bk-empty">暂无账本流水（未设放款/还款账户，或尚无放款/还款）。</div>';
        return;
      }
      txBox.innerHTML='<div class="bk-table-wrap"><table class="bk-table"><thead><tr>'
        +'<th>时间</th><th>类型</th><th class="bk-num">金额</th><th>账户</th><th>备注</th></tr></thead><tbody>'
        +items.map(function(t){
          var sign=TX_IN[t.transaction_type]?1:(TX_OUT[t.transaction_type]?-1:0);
          return '<tr><td class="bk-nowrap bk-muted">'+esc(fmtTs(t.transaction_at))+'</td>'
            +'<td>'+esc(zh(TX_TYPES,t.transaction_type))+'</td>'
            +'<td class="bk-num">'+(sign===0?money(t.amount_cents,t.currency):signed(sign*t.amount_cents,t.currency))+'</td>'
            +'<td>'+esc(acctName(t.account_id))+'</td>'
            +'<td class="bk-muted">'+esc(t.note||'')+'</td></tr>';
        }).join('')+'</tbody></table></div>';
    }).catch(function(e){
      var txBox=g('bk-loan-tx');
      if(txBox)txBox.innerHTML='<div class="bk-empty">流水加载失败：'+esc(String((e&&e.message)||e))+'</div>';
    });
  }

  /* ---- 动作：授信额度 ---- */
  function formNewCreditLine(){
    openModal('creditline',sheetHead('新建授信额度')
      +'<div class="bk-note">授信额度 = 给借款方的总限额。放款占用、还款/结清释放；审批与放款时超额拦截（409）。</div>'
      +'<div class="bk-form">'
      +'<label>额度名 *<input id="bk-cl-name" placeholder="如：某某公司综合授信"/></label>'
      +'<label>额度（元）*<input id="bk-cl-limit" type="number" step="0.01" min="0" placeholder="0.00"/></label>'
      +'<label>币种<input id="bk-cl-currency" value="CNY"/></label>'
      +'<label>借款方实体 ID<input id="bk-cl-borrower" placeholder="选填，UUID"/></label>'
      +'<label>到期日<input id="bk-cl-expires" type="date"/></label>'
      +'<label class="full">备注<textarea id="bk-cl-note" rows="2"></textarea></label>'
      +'</div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="submitcreditline" type="button">创建</button></div>');
  }
  function formEditCreditLine(id){
    var cl=findCreditLine(id);
    if(!cl){toast('未找到授信额度（点「刷新」重试）',true);return;}
    var stOpts=Object.keys(CREDIT_LINE_STATUSES).map(function(k){
      return '<option value="'+k+'"'+(cl.status===k?' selected':'')+'>'+CREDIT_LINE_STATUSES[k]+'</option>';}).join('');
    openModal('creditline',sheetHead('编辑授信 · '+cl.line_name)
      +'<div class="bk-form">'
      +'<label>额度（元）<input id="bk-cl-limit" type="number" step="0.01" min="0" value="'+(cl.limit_cents/100).toFixed(2)+'"/></label>'
      +'<label>状态<select id="bk-cl-status">'+stOpts+'</select></label>'
      +'<label class="full">备注<textarea id="bk-cl-note" rows="2">'+esc(cl.note||'')+'</textarea></label>'
      +'</div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="submitcreditline" data-id="'+esc(cl.id)+'" type="button">保存</button></div>');
  }
  function submitCreditLine(aid){
    var o=owner();
    if(!o){toast('请先在工具栏填写 owner_entity_id',true);return;}
    if(aid){
      var patch={};
      var lim=num('bk-cl-limit');
      if(lim!=null&&lim>=0)patch.limit_cents=Math.round(lim*100);
      var stt=val('bk-cl-status');
      if(stt)patch.status=stt;
      patch.note=val('bk-cl-note')||null;
      api('PATCH','/v1/finance/credit-lines/'+aid,patch).then(function(){
        closeModal();toast('授信额度已更新');afterLoanChange();
      }).catch(function(e){toast('更新失败：'+((e&&e.message)||e),true);});
      return;
    }
    var name=val('bk-cl-name');
    var limit=num('bk-cl-limit');
    if(!name){toast('额度名必填',true);return;}
    if(limit==null||!(limit>=0)){toast('请填写额度',true);return;}
    var body={owner_entity_id:o,line_name:name,
      limit_cents:Math.round(limit*100),
      currency:(val('bk-cl-currency')||'CNY').toUpperCase(),
      status:'ACTIVE'};
    var b=val('bk-cl-borrower');
    if(b)body.borrower_entity_id=b;
    var ex=val('bk-cl-expires');
    if(ex)body.expires_on=ex;
    var note=val('bk-cl-note');
    if(note)body.note=note;
    api('POST','/v1/finance/credit-lines',body).then(function(){
      closeModal();toast('授信额度已创建');afterLoanChange();
    }).catch(function(e){toast('创建失败：'+((e&&e.message)||e),true);});
  }

  /* ---- 动作：贷款 ---- */
  function formNewLoan(){
    Promise.all([ensureCreditLines(),ensureAccounts()]).then(function(){
      var lineOpts='<option value="">不挂授信</option>'+(st.creditLines.items||[])
        .filter(function(cl){return cl.status==='ACTIVE';})
        .map(function(cl){
          return '<option value="'+esc(cl.id)+'">'+esc(cl.line_name)+'（可用 '+money(cl.available_cents,cl.currency)+'）</option>';}).join('');
      var acctOpts='<option value="">不设</option>'+(st.accounts||[])
        .filter(function(a){return a.status==='ACTIVE';})
        .map(function(a){
          return '<option value="'+esc(a.id)+'">'+esc(a.account_name)+'（'+esc(a.currency)+'）</option>';}).join('');
      var typeOpts=Object.keys(LOAN_TYPES).map(function(k){
        return '<option value="'+k+'">'+LOAN_TYPES[k]+'</option>';}).join('');
      openModal('loan',sheetHead('新建贷款申请')
        +'<div class="bk-note">流程：申请 → 审批（超额/质押缺失拦截）→ 放款（占用授信 + 落放款出账）→ 还款（先息后本 + 释放授信）→ 结清/核销。应收质押类须登记质押应收金额。</div>'
        +'<div class="bk-form">'
        +'<label>贷款名 *<input id="bk-ln-name" placeholder="如：某某公司流动资金贷"/></label>'
        +'<label>类型<select id="bk-ln-type">'+typeOpts+'</select></label>'
        +'<label>本金（元）*<input id="bk-ln-principal" type="number" step="0.01" min="0" placeholder="0.00"/></label>'
        +'<label>年利率 %<input id="bk-ln-rate" type="number" step="0.01" min="0" placeholder="如 4.35（=435bp）"/></label>'
        +'<label>期限（月）<input id="bk-ln-term" type="number" min="1" placeholder="选填"/></label>'
        +'<label>授信额度<select id="bk-ln-line">'+lineOpts+'</select></label>'
        +'<label>放款账户<select id="bk-ln-disb">'+acctOpts+'</select></label>'
        +'<label>还款账户<select id="bk-ln-repay">'+acctOpts+'</select></label>'
        +'<label>质押应收（元）<input id="bk-ln-pledged" type="number" step="0.01" min="0" placeholder="应收质押必填"/></label>'
        +'<label class="full">担保/质押说明<textarea id="bk-ln-collateral" rows="2" placeholder="抵押物 / 质押 / 保证说明"></textarea></label>'
        +'<label class="full">备注<textarea id="bk-ln-note" rows="2"></textarea></label>'
        +'</div>'
        +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
        +'<button class="bk-btn pri" data-act="submitloan" type="button">提交申请</button></div>');
    }).catch(function(e){toast('加载失败：'+((e&&e.message)||e),true);});
  }
  function submitNewLoan(){
    var name=val('bk-ln-name');
    var principal=num('bk-ln-principal');
    if(!name){toast('贷款名必填',true);return;}
    if(principal==null||!(principal>=0)){toast('请填写本金',true);return;}
    var o=owner();
    if(!o){toast('请先在工具栏填写 owner_entity_id',true);return;}
    var body={owner_entity_id:o,loan_name:name,
      loan_type:val('bk-ln-type')||'TERM',
      principal_cents:Math.round(principal*100)};
    var rate=num('bk-ln-rate');
    if(rate!=null)body.interest_rate_bp=Math.round(rate*100);
    var term=num('bk-ln-term');
    if(term!=null&&term>0)body.term_months=Math.round(term);
    var line=val('bk-ln-line');
    if(line)body.credit_line_id=line;
    var disb=val('bk-ln-disb');
    if(disb)body.disbursement_account_id=disb;
    var rep=val('bk-ln-repay');
    if(rep)body.repayment_account_id=rep;
    var pledged=num('bk-ln-pledged');
    if(pledged!=null&&pledged>0)body.pledged_receivables_cents=Math.round(pledged*100);
    var coll=val('bk-ln-collateral');
    if(coll)body.collateral_description=coll;
    var note=val('bk-ln-note');
    if(note)body.note=note;
    api('POST','/v1/finance/loans',body).then(function(){
      closeModal();toast('贷款申请已提交（APPLIED），去审批');afterLoanChange();
    }).catch(function(e){toast('提交失败：'+((e&&e.message)||e),true);});
  }
  function formApprove(l){
    openModal('loan',sheetHead('审批 · '+l.loan_name)
      +'<div class="bk-note">核准额默认本金；超授信额度将被拦截（409）。应收质押贷须已登记质押应收金额，否则 422。</div>'
      +'<div class="bk-form">'
      +'<label>核准额（元）<input id="bk-ln-appr" type="number" step="0.01" min="0" value="'+(l.principal_cents/100).toFixed(2)+'"/></label>'
      +'<label>年利率 %<input id="bk-ln-appr-rate" type="number" step="0.01" min="0" value="'+(l.interest_rate_bp/100).toFixed(2)+'"/></label>'
      +'<label class="full">审批备注<textarea id="bk-ln-appr-note" rows="2"></textarea></label>'
      +'</div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="submitapprove" data-id="'+esc(l.id)+'" type="button">确认审批</button></div>');
  }
  function submitApprove(aid){
    var body={};
    var appr=num('bk-ln-appr');
    if(appr!=null)body.approved_cents=Math.round(appr*100);
    var rate=num('bk-ln-appr-rate');
    if(rate!=null)body.interest_rate_bp=Math.round(rate*100);
    var note=val('bk-ln-appr-note');
    if(note)body.decision_note=note;
    api('POST','/v1/finance/loans/'+aid+'/approve',body).then(function(d){
      closeModal();toast('已审批：'+money(d.approved_cents,d.currency));afterLoanChange();
    }).catch(function(e){toast('审批失败：'+((e&&e.message)||e),true);});
  }
  function formReject(l){
    openModal('loan',sheetHead('拒绝 · '+l.loan_name)
      +'<div class="bk-form"><label class="full">拒绝理由<textarea id="bk-ln-rej-note" rows="3"></textarea></label></div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="submitreject" data-id="'+esc(l.id)+'" type="button">确认拒绝</button></div>');
  }
  function submitReject(aid){
    var body={};
    var note=val('bk-ln-rej-note');
    if(note)body.decision_note=note;
    api('POST','/v1/finance/loans/'+aid+'/reject',body).then(function(){
      closeModal();toast('贷款已拒绝');afterLoanChange();
    }).catch(function(e){toast('操作失败：'+((e&&e.message)||e),true);});
  }
  function formRepay(l){
    openModal('loan',sheetHead('还款 · '+l.loan_name)
      +'<div class="bk-note">未结本金 '+money(l.outstanding_principal_cents,l.currency)+' / 未结利息 '+money(l.outstanding_interest_cents,l.currency)
      +'。默认先息后本自动分摊；还款落 LOAN_REPAYMENT 入账并按归还本金释放授信。</div>'
      +'<div class="bk-form">'
      +'<label>还款额（元）*<input id="bk-ln-rp-amt" type="number" step="0.01" min="0" placeholder="0.00"/></label>'
      +'<label>其中本金（元）<input id="bk-ln-rp-prin" type="number" step="0.01" min="0" placeholder="选填，空则自动"/></label>'
      +'<label>其中利息（元）<input id="bk-ln-rp-int" type="number" step="0.01" min="0" placeholder="选填，空则自动"/></label>'
      +'<label class="full">备注<input id="bk-ln-rp-note" placeholder="选填"/></label>'
      +'</div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="submitrepay" data-id="'+esc(l.id)+'" type="button">确认还款</button></div>');
  }
  function submitRepay(aid){
    var amt=num('bk-ln-rp-amt');
    if(amt==null||!(amt>0)){toast('还款额需大于 0',true);return;}
    var body={amount_cents:Math.round(amt*100)};
    var prin=num('bk-ln-rp-prin');
    if(prin!=null)body.principal_cents=Math.round(prin*100);
    var inte=num('bk-ln-rp-int');
    if(inte!=null)body.interest_cents=Math.round(inte*100);
    var note=val('bk-ln-rp-note');
    if(note)body.note=note;
    api('POST','/v1/finance/loans/'+aid+'/repay',body).then(function(d){
      closeModal();toast('已还款，当前状态：'+zh(LOAN_STATUSES,d.status));afterLoanChange();
    }).catch(function(e){toast('还款失败：'+((e&&e.message)||e),true);});
  }
  function formSettle(l){
    openModal('loan',sheetHead('结清 / 核销 · '+l.loan_name)
      +'<div class="bk-note">剩余未结本金 '+money(l.outstanding_principal_cents,l.currency)+' 将清零，授信占用全部释放。'
      +'结清=贷款结束（正常应先通过「还款」还清）；核销=确认为坏账清零（WRITTEN_OFF）。</div>'
      +'<div class="bk-form">'
      +'<label>方式<select id="bk-ln-st-mode"><option value="0">结清（SETTLED）</option><option value="1">核销（WRITTEN_OFF）</option></select></label>'
      +'<label class="full">备注<textarea id="bk-ln-st-note" rows="2"></textarea></label>'
      +'</div>'
      +'<div class="bk-sheet-actions"><button class="bk-btn" data-close type="button">取消</button>'
      +'<button class="bk-btn pri" data-act="submitsettle" data-id="'+esc(l.id)+'" type="button">确认</button></div>');
  }
  function submitSettle(aid){
    var body={write_off:val('bk-ln-st-mode')==='1'};
    var note=val('bk-ln-st-note');
    if(note)body.note=note;
    api('POST','/v1/finance/loans/'+aid+'/settle',body).then(function(d){
      closeModal();toast(d.status==='WRITTEN_OFF'?'已核销':'已结清');afterLoanChange();
    }).catch(function(e){toast('操作失败：'+((e&&e.message)||e),true);});
  }
  function loanAction(action,id){
    var l=findLoan(id);
    if(!l){toast('未找到贷款（点「刷新」重试）',true);return;}
    if(action==='approve'){formApprove(l);return;}
    if(action==='reject'){formReject(l);return;}
    if(action==='repay'){formRepay(l);return;}
    if(action==='settle'){formSettle(l);return;}
    if(action==='disburse'){
      if(!confirm('确认放款「'+l.loan_name+'」'+money(l.approved_cents,l.currency)+'？\\n将占用授信额度，并'+(l.disbursement_account_id?'在放款账户落一笔放款出账。':'（未设放款账户，不落账）。')))return;
      api('POST','/v1/finance/loans/'+id+'/disburse').then(function(d){
        toast('已放款，状态：'+zh(LOAN_STATUSES,d.status));afterLoanChange();
      }).catch(function(e){toast('放款失败：'+((e&&e.message)||e),true);});
      return;
    }
    if(action==='default'){
      if(!confirm('确认将「'+l.loan_name+'」标记为违约？（留审计记录）'))return;
      api('POST','/v1/finance/loans/'+id+'/default').then(function(){
        toast('已标记违约');afterLoanChange();
      }).catch(function(e){toast('操作失败：'+((e&&e.message)||e),true);});
      return;
    }
    if(action==='accrue'){
      api('POST','/v1/finance/loans/'+id+'/accrue').then(function(d){
        toast('已计息：未结利息 '+money(d.outstanding_interest_cents,d.currency));afterLoanChange();
      }).catch(function(e){toast('计息失败：'+((e&&e.message)||e),true);});
      return;
    }
  }

  /* ---- 视图：对账（062 对账 + 063 余额实时同步） ---- */
  function vRecon(box){
    if(st.error&&!st.recon){box.innerHTML=errCard();return;}
    if(!st.recon&&!st.loading.recon){
      box.innerHTML=loadingCard();
      ensure('recon','/v1/finance/reconciliation'+(owner()?ownerQs():'?')).then(function(){invalidate();})
        .catch(function(){invalidate();});
      return;
    }
    if(st.loading.recon){box.innerHTML=loadingCard();return;}
    var d=st.recon;
    if(!d){box.innerHTML=errCard();return;}
    var accts=d.accounts||[];
    var issues=d.issues||[];
    var issueCls={error:'bad',warn:'warn'};
    var acctRows=accts.map(function(a){
      var drift=(a.stored_balance_cents||0)-(a.ledger_net_cents||0);
      var stCls=a.status==='ACTIVE'?'ok':(a.status==='FROZEN'?'warn':'mut');
      return '<tr>'
        +'<td><a href="javascript:void(0)" data-acct="'+esc(a.account_id)+'" style="color:var(--accent);text-decoration:none;font-weight:600">'+esc(a.account_name)+'</a></td>'
        +'<td>'+esc(a.currency)+'</td>'
        +'<td><span class="bk-badge '+stCls+'">'+esc(zh(ACCOUNT_STATUSES,a.status))+'</span></td>'
        +'<td class="bk-num">'+money(a.stored_balance_cents,a.currency)+'</td>'
        +'<td class="bk-num">'+money(a.ledger_net_cents,a.currency)+'</td>'
        +'<td class="bk-num '+(drift===0?'bk-muted':(drift>0?'in':'out'))+'">'+(drift===0?'✓ 平':(drift>0?'+':'')+money(drift,a.currency))+'</td>'
        +'<td class="bk-num bk-muted">'+a.transaction_count+'</td>'
        +'<td class="bk-nowrap bk-muted">'+fmtTs(a.last_transaction_at)+'</td>'
        +'</tr>';
    }).join('');
    var issueHtml=issues.length
      ?('<div class="bk-card"><h3>问题清单<span class="hint">共 '+issues.length+' 项</span></h3>'
        +issues.map(function(iss){
          return '<div class="bk-note" style="margin-top:6px">'
            +'<span class="bk-badge '+(issueCls[iss.severity]||'mut')+'">'+esc(iss.severity==='error'?'错误':(iss.severity==='warn'?'警告':iss.severity))+'</span> '
            +'<code style="font-size:11px">'+esc(iss.code)+'</code>：'+esc(iss.detail)+'</div>';
        }).join('')+'</div>')
      :cardHtml('<div class="bk-empty" style="color:var(--ok)">✓ 未发现对账问题：账实一致、转账双腿平衡、贷款/授信完整。</div>');
    box.innerHTML=
      '<div class="bk-card"><div class="bk-detail-head"><h3 style="margin:0">对账 · 账实核对<span class="hint">063 起余额由账本触发器实时同步，账实应恒一致；差异 ≠ 0 说明余额被手工改动过</span></h3>'
      +'<div class="sp"><button class="bk-btn" id="bk-recon-refresh" type="button">重新对账</button></div></div>'
      +'<div class="bk-kpis" style="margin-top:10px">'
      +'<div class="bk-kpi"><div class="k">账户总数</div><div class="v">'+d.total_accounts+'</div></div>'
      +'<div class="bk-kpi"><div class="k">对账问题</div><div class="v '+(d.issue_count>0?'out':'in')+'">'+d.issue_count+'</div></div>'
      +'<div class="bk-kpi"><div class="k">负余额账户</div><div class="v '+(d.negative_balance_count>0?'out':'in')+'">'+d.negative_balance_count+'</div></div>'
      +'</div></div>'
      +'<div class="bk-card" style="margin-top:10px"><h3>账户账实核对</h3>'
      +(accts.length
        ?('<div class="bk-table-wrap"><table class="bk-table"><thead><tr>'
          +'<th>账户</th><th>币种</th><th>状态</th><th class="bk-num">存储余额</th><th class="bk-num">账本净额</th>'
          +'<th class="bk-num">差异</th><th class="bk-num">笔数</th><th>最近交易</th></tr></thead><tbody>'
          +acctRows+'</tbody></table></div>')
        :'<div class="bk-empty">暂无账户。</div>')
      +'</div>'
      +'<div style="margin-top:10px">'+issueHtml+'</div>';
    var rb=g('bk-recon-refresh');
    if(rb)rb.addEventListener('click',function(){st.recon=null;invalidate();});
  }

  /* ---- 入口 ---- */
  function open(){
    var host=document.getElementById('bank-module');
    if(!host)return;
    if(!st.inited){
      st.inited=true;
      injectCss();
      buildShell(host);
    }
    paintBar();
    render();
  }

  function onToolbarSave(){
    if(!st.inited)return;
    reloadAll();
  }

  return {open:open,onToolbarSave:onToolbarSave,onScopeChange:onScopeChange};
})();
