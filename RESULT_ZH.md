# OntBreeding RC8 鍦ㄧ嚎鍞竴瀹夎鐗?鈥?缁撴灉涓庨獙鏀?
**鏈€缁堢姸鎬侊細`ONLINE_READY_WITH_DECLARED_GAPS`锛堜笉鍐?FULL锛?*

鏈粨鏋滃寘鍙湁涓€绉嶅彂琛屽舰鎬侊細鍦ㄧ嚎瀹屾暣瀹夎鐗堛€傜绾垮甯堢増銆佺绾挎暟鎹寘銆佸弻鍙戣骞跺瓨鏂规宸插彇娑堛€傞粯璁や竴娆?YES 浼氫笅杞藉彲鍚堟硶鍖垮悕/鍏紑鑾峰彇鐨勫畼鏂硅祫婧愶紝**Genesys 绛夐渶娉ㄥ唽/鍑嵁鐨勮祫婧愰粯璁ゅ０鏄庤烦杩囥€佷笉闃诲鍏朵粬鍔熻兘**锛涘彧鏈夋樉寮忎紶 `-GenesysLegacyDb` 鏃舵墠瀵煎叆鍘?RC8 鏈湴蹇収锛堝彲閫夌殑鈥滆€佹柟娉曗€濆鐜帮紝涓嶆槸榛樿瀹夎锛夈€?
## 浜や粯鐗?
| 鏂囦欢 | 璇存槑 |
|---|---|
| `OntBreeding_RC8_Online_Software.zip` | 鍞竴杞欢鍙戣鍖咃紝41,762,893 B |
| `ONLINE_INSTALL_ZH.md` | 涓€娆?YES 瀹夎璇存槑 |
| `acceptance_final.json` | 骞插噣鏁版嵁鐩綍 + 鐙珛 DSH profile 鐨勭湡瀹為獙鏀舵姤鍛?|
| `gui_acceptance.json` / `gui_shots/` | 鐪熷疄 Chrome GUI 楠屾敹锛?2/12 閫氳繃锛? 寮犳埅鍥?|
| `ACQUISITION_MATRIX.csv` | handoff 29 椤硅祫婧?鈫?鏈湴鍥炴墽鐨勯€愰」鐘舵€?|
| `PARITY_DIFF.csv` | 2025 鍩虹嚎 vs 褰撳墠琛屾暟宸紓 |
| `ONLINE_RESULT.json` | 鏈哄櫒鍙缁撹锛堝惈鍙€夌殑 legacy 楠屾敹锛?|
| `acquisition_receipts.json` | 姣忚祫婧?URL/瀛楄妭/SHA-256/鐘舵€佸洖鎵?|
| `acquisition_summary.json` | 蹇呴渶璧勬簮 22 椤归€氳繃锛汫enesys 璁板綍涓?`SKIPPED_ACCOUNT_REQUIRED` |

杞欢鍖?SHA-256锛歚0fa5fd714b44f3ecea48dfacbfdc4c3dfc5059d019bc83f0075701c769340a4c`

## 鐪熷疄鐜

- 杞欢锛歊C8锛屾彃浠?`3.1.0-rc.29`锛屾湰浣撳寘 `0.7.0-v077-candidate-molecular`
- 骞插噣鏁版嵁鐩綍锛歚D:\harness\rc8_fp\online_clean\data`锛堜笉鍚?Genesys 琛級
- DSH锛氱嫭绔?profile `ontclean`锛岀鍙?62963锛涗笉浣跨敤鍘熺數鑴?profile
- 鍘?RC8 瀹炰緥 `D:\harness\ontbreed-v2-data` **鏈淇敼**锛涢粯璁ゅ畨瑁呬笉璇诲彇瀹?- 鏃犱护鐗屻€佹棤绉佹湁鏁版嵁杩涘叆杞欢鍖呮垨鏈粨鏋滃寘

## 榛樿楠屾敹锛堝共鍑€銆佹棤 Genesys锛?
| 椤?| 缁撴灉 |
|---|---|
| 鏈綋 MCP 宸ュ叿 | 23/23 |
| 鏁版嵁鏌ヨ宸ュ叿 | **25/26**锛堝敮涓€缂哄彛锛歚ont_get_accession`锛孏enesys 鏈畨瑁咃級 |
| 19 鏉＄鐮旇矾绾?/ 19 dossier | 19 / 19 |
| P7R 10 涓涓€鏂硅祫浜?| 鍏ㄩ儴瀛楄妭涓?SHA-256 鍖归厤 |
| GUI锛圕hrome 鐪熷疄 DOM锛?| 12/12锛岄€氳繃 |
| HTTP 绔偣 | 鏃犲け璐ラ」 |
| 琛?| **29/39**锛堢己 10 寮?Genesys 鎶ょ収琛紝灞炲０鏄庣己鍙ｏ級 |
| 鎬昏鏁?| **15,485,858**锛堝熀绾?15,023,160锛涘樊寮傝涓嬶級 |

`ont_resolve`銆丟DR 绉嶈川/鍩哄洜/QTL/琛ㄥ瀷/鍥捐氨銆丳PI銆佽〃杈俱€佹枃鐚€?9 璺嚎銆丟UI 鍧囧彲姝ｅ父浣跨敤锛汫enesys 缂哄け涓嶄細鍏抽棴 GDR 鑳藉姏銆?
## 浣犵粰鐨?token 鍦ㄥ摢閲岋紝瀹夎鍣ㄥ埌搴曠敤娌＄敤

- 鍘熸枃浠跺湪锛歚D:\harness\ontbreed-v2-data\genesys_token.txt`锛?5 B锛?3 涓瓧绗︼紝SHA-256 `BEE1D24A鈥?BF2E7`銆?- 涓婁竴鐗堝畨瑁呭櫒纭疄鍙杩涚▼鐜鍙橀噺锛?*娌℃湁鑷姩璇诲彇杩欎釜鏂囦欢**锛岃繖鏄疄闄呯己闄枫€傜幇鍦ㄥ凡鏀规垚鑰佹柟娉曪細
  - 浼樺厛璇?`$env:ONTBREED_GENESYS_API_TOKEN`锛?  - 鍏舵璇?`$env:ONTBREED_GENESYS_TOKEN_FILE`锛?  - 鍐嶈嚜鍔ㄨ `<DataDir>\genesys_token.txt` 鎴?`<DataDir>\..\genesys_token.txt`锛?  - 鍙褰曗€滄壘鍒颁簡鏂囦欢璺緞鈥濓紝**浠庝笉璁板綍 token 鍊?*銆?- 鎴戠敤璇ユ枃浠跺疄闄呰姹備簡 Genesys `API-Token`銆乣Bearer`銆佹棫 `api/v2` 璺緞锛屽苟灏濊瘯鎸?`client_id.client_secret` 鎷嗗紑璧?OAuth锛屽潎杩斿洖 **401 / invalid_client**銆傚洜姝や笉鏄€滄病鐢ㄢ€濓紝鑰屾槸杩欎釜 token 宸插け鏁堟垨鏍煎紡涓嶆槸褰撳墠 API Token銆?- 鎸変綘鐨勬寚绀猴紝401 鍚庡彲浠ョ敤**鏄惧紡鑰佹柟娉?*瀵煎叆鍘?RC8 鐨?10 寮?`genesys_*` 琛紙206,590 琛岋級锛?  ```powershell
  powershell -NoProfile -ExecutionPolicy Bypass -File installer\install_online.ps1 -Yes `
    -GenesysLegacyDb 'D:\harness\ontbreed-v2-data\ontbreed.sqlite'
  ```
  璇ユā寮忓疄娴?**26/26 宸ュ叿銆?9/39 琛?*锛屼絾瀹冩槸**澹版槑杩囩殑鍘嗗彶蹇収**锛屼笉鏄粯璁ゅ畨瑁咃紱鍥炴墽 `genesys_legacy_receipt.json` 璁板綍婧愬簱璺緞銆丼HA-256銆侀€愯〃琛屾暟鍜屸€滈潪瀹炴椂 API 鍝嶅簲鈥濄€傚師搴撳彧璇伙紝鏈淇敼銆?- **榛樿瀹夎涓嶄細鑷姩瀵煎叆鏃у簱**锛屼互淇濊瘉骞插噣鏈哄櫒鍙鐜帮紱涓嶄吉閫?token/璁稿彲銆倀oken 涓嶈鍐嶅彂鍒拌亰澶╃獥鍙ｃ€?
## 榛樿浠嶄笌 2025 鍩虹嚎涓嶅悓鐨勮鏁?
| 琛?| 2025 鍩虹嚎 | 褰撳墠 | 鍘熷洜 |
|---|---:|---:|---|
| gdr_marker | 292,269 | 975,605 | GDR 2026 娲诲簱瀵煎嚭鏇村 GDDH13 瀹氫綅鏍囪 |
| gdr_qtl | 32,656 | 66,819 | GDR 娲诲簱鐗堟湰宸紓 |
| gdr_germplasm | 45,974 | 43,870 | GDR Malus 鎶ょ収瀵煎嚭淇 |
| phenotype | 41,890 | 41,372 | 宸茶ˉ peach 13,334 + NIAB 3,019锛涗粛缂?518 琛?REFPOP 涓婃父棰勬祴蹇収锛堥潪鍏紑鍘熷琛級 |
| expression | 1,022,781 | 977,718 | GSE345841 宸叉仮澶嶏紱SRR3384922 salmon pilot 鏈噸鏂颁笅杞?|
| literature_fulltext | 298 | 298 | 涓庡熀绾夸竴鑷?|
| genesys_* 鍗佽〃 | 206,590 | 0锛堥粯璁わ級 | 榛樿璺宠繃锛涙樉寮?`-GenesysLegacyDb` 鏃朵负 206,590 legacy |

GDR 鏄椿绛栧睍搴擄紝瀹夎鍣ㄤ笉鎴柇銆佷笉鍥炲～鏃ц鏉ュ噾鍩虹嚎锛涙姤鍛婂悓鏃剁粰鍑哄熀绾裤€佸綋鍓嶅€煎拰宸紓鍘熷洜銆?
## 涓轰粈涔堜粛涓嶅啓 FULL_DEMO_READY

榛樿骞插噣瀹夎鍔熻兘 25/26銆?9/39锛涙樉寮?legacy 妯″紡鍔熻兘 26/26銆?9/39锛屼絾鎬昏鏁颁粛涓?15,692,503 鈮?15,023,160銆俙FULL_DEMO_READY` 瑕佹眰鍏ㄩ儴鍘熷熀绾垮姛鑳戒笌琛屾暟绮剧‘閫氳繃锛涘綋鍓嶅彧鑳借瘹瀹炲０鏄?`ONLINE_READY_WITH_DECLARED_GAPS`锛堟樉寮?legacy 涔熶笉鏀瑰啓鎴?FULL锛夈€傚樊寮傛潵鑷?GDR 娲诲簱銆丷EFPOP/SRR 鏈叕寮€蹇収銆?1 绡囬澶?OA 鍏ㄦ枃鍜?Genesys 鍑嵁/legacy銆?
## 澶嶇幇/閲嶈窇

```powershell
# 榛樿骞插噣鍦ㄧ嚎瀹夎锛圙enesys 鏃犳湁鏁堝嚟鎹椂澹版槑璺宠繃锛?powershell -NoProfile -ExecutionPolicy Bypass -File installer\install_online.ps1 -Yes

# 浣犺姹傜殑鈥滆€佹柟娉曗€濇樉寮忓鐜帮紙浠呮湰鍦拌瘎瀹★紱涓嶆槸榛樿锛?powershell -NoProfile -ExecutionPolicy Bypass -File installer\install_online.ps1 -Yes `
  -GenesysLegacyDb 'D:\harness\ontbreed-v2-data\ontbreed.sqlite'

# 宸叉湁鏁版嵁鐩綍锛屼粎琛ラ綈寤哄簱
python -m online_acquire --data-dir <鏁版嵁鐩綍> --yes --build-only --resume
```

## 鏉冨埄杈圭晫

owner 鎺堟潈鑼冨洿浠呴檺瀵煎笀闈炲叕寮€璇勫 + 鎸囧畾鎺ユ敹浜烘満鍣ㄥ畨瑁咃紱`public_release=false`銆侴DR銆丟enesys銆丟DDH13銆丼TRING銆並EGG銆丒urope PMC銆丒nsembl銆丟O 浠嶅彈鍚勮嚜鍘熷鏉℃绾︽潫锛沷wner 鎺堟潈涓嶈兘閲嶆柊璁稿彲绗笁鏂规暟鎹€傞粯璁ゅ畨瑁呬笉鎼哄甫 Genesys 蹇収锛沴egacy 鍥炴墽 `redistribution=DENY`锛屼粎闄愭湰鏈烘湰鍦扮爺绌讹紝绂佹鍐嶅垎鍙戞垨涓婁紶鍏叡 GitHub銆?

