const KEY='thavy_cart';
function cart(){try{return JSON.parse(localStorage.getItem(KEY)||'[]')}catch(e){return []}}
function saveCart(c){localStorage.setItem(KEY,JSON.stringify(c));renderCart()}
function addToCart(id,name,price,stock){let c=cart(),x=c.find(i=>i.id===id);if(x){if(x.qty>=stock){alert('មិនមានស្តុកគ្រប់គ្រាន់ទេ');return}x.qty++}else c.push({id,name,price,qty:1});saveCart(c);toggleCart(true)}
function renderCart(){let c=cart();let count=c.reduce((s,x)=>s+x.qty,0);let el=document.getElementById('cart-count');if(el)el.textContent=count;let items=document.getElementById('cart-items');if(items)items.innerHTML=c.map(x=>`<div class="cart-row"><div><b>${escapeHtml(x.name)}</b><small>${x.price.toFixed(2)} × ${x.qty}</small></div><div><button onclick="changeQty(${x.id},-1)">−</button><button onclick="changeQty(${x.id},1)">+</button></div></div>`).join('')||'<p>កន្ត្រកទទេ</p>';let total=document.getElementById('cart-total');if(total)total.textContent=c.reduce((s,x)=>s+x.price*x.qty,0).toFixed(2)}
function changeQty(id,d){let c=cart(),x=c.find(i=>i.id===id);if(x){x.qty+=d;if(x.qty<1)c=c.filter(i=>i.id!==id)}saveCart(c)}
function toggleCart(force){let p=document.getElementById('cart-panel');if(!p)return;p.classList.toggle('open',force===true?true:force===false?false:!p.classList.contains('open'));renderCart()}
function goCheckout(){if(!cart().length){alert('កន្ត្រកទទេ');return}location.href='/checkout'}
function escapeHtml(s){return String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))}
document.addEventListener('DOMContentLoaded',renderCart);
