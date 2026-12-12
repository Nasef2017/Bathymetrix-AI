"""Canonical labels for new review controls;eight complete UI catalogs."""
KEYS='intro add review pairs preview accept accepted show folder mean spatial confirm data info copy clear find technical current candidate field value'.split()
CATALOGS={
'en':'Optional correction from control points. Review, Run correction, then Accept. No additional filters.|Add control points…|Review control points|View matched points|Run correction|Accept corrected map|Accepted|Preview selected output|Open correction folder|Mean Vertical Shift|Spatial correction · GPR / RBF|Confirm source datum and metre units|Control data|Info · visible outputs|Copy|Clear|Find a field or value|Technical details|Current accepted result|New preview · not applied|Field|Value',
'ar':'تصحيح اختياري بنقاط التحكم. راجع ثم شغّل التصحيح واعتمد. دون فلاتر إضافية.|إضافة نقاط تحكم…|مراجعة نقاط التحكم|عرض النقاط المطابقة|تشغيل التصحيح|اعتماد الخريطة المصححة|تم الاعتماد|معاينة المخرج المحدد|فتح مجلد التصحيح|إزاحة رأسية متوسطة|تصحيح مكاني · GPR / RBF|أؤكد مرجع البيانات والوحدة بالمتر|بيانات التحكم|معلومات · المخرجات الظاهرة|نسخ|مسح|البحث عن حقل أو قيمة|تفاصيل فنية|النتيجة المعتمدة الحالية|معاينة جديدة · لم تعتمد|الحقل|القيمة',
'fr':'Correction facultative par points de contrôle. Vérifier,puis prévisualiser et accepter. Aucun filtre supplémentaire.|Ajouter des points…|Vérifier les points|Voir les points associés|Aperçu de correction|Accepter la carte corrigée|Accepté|Afficher le résultat choisi|Ouvrir le dossier|Décalage vertical moyen|Correction spatiale · GPR / RBF|Confirmer référence et mètres|Données de contrôle|Info · résultats visibles|Copier|Effacer|Chercher un champ ou une valeur|Détails techniques|Résultat actuel accepté|Nouvel aperçu · non appliqué|Champ|Valeur',
'sw':'Marekebisho ya hiari kwa pointi za udhibiti. Kagua,hakiki,kisha kubali. Hakuna vichujio vya ziada.|Ongeza pointi…|Kagua pointi|Onyesha pointi zinazolingana|Hakiki marekebisho|Kubali ramani iliyorekebishwa|Imekubaliwa|Hakiki tokeo lililochaguliwa|Fungua folda|Uhamisho wima wa wastani|Marekebisho ya anga · GPR / RBF|Thibitisha rejea na mita|Data ya udhibiti|Maelezo · matokeo yanayoonekana|Nakili|Futa|Tafuta uga au thamani|Maelezo ya kiufundi|Tokeo la sasa lililokubaliwa|Hakikisho jipya · halijatumika|Uga|Thamani',
'ja':'基準点による任意補正。確認、プレビュー、承認の順に進みます。追加フィルターは適用しません。|基準点を追加…|基準点を確認|対応する点を表示|補正をプレビュー|補正済み地図を承認|承認済み|選択した出力を表示|補正フォルダーを開く|平均鉛直シフト|空間補正 · GPR / RBF|元の鉛直基準とメートル単位を確認|基準点データ|情報 · 表示中の出力|コピー|クリア|フィールドまたは値を検索|技術情報|現在の承認済み結果|新しいプレビュー · 未適用|フィールド|値',
'zh':'可选的控制点校正。先检查、预览，再接受。不应用额外滤波。|添加控制点…|检查控制点|查看匹配点|预览校正|接受校正地图|已接受|预览所选输出|打开校正文件夹|平均垂直偏移|空间校正 · GPR / RBF|确认源垂直基准和米单位|控制点数据|信息 · 可见输出|复制|清除|查找字段或数值|技术详情|当前已接受的结果|新预览 · 未应用|字段|数值',
'it':'Correzione facoltativa con punti di controllo. Verificare,visualizzare e accettare. Nessun filtro aggiuntivo.|Aggiungi punti…|Verifica punti|Mostra punti abbinati|Anteprima correzione|Accetta mappa corretta|Accettato|Visualizza risultato scelto|Apri cartella|Spostamento verticale medio|Correzione spaziale · GPR / RBF|Conferma riferimento e metri|Dati di controllo|Info · risultati visibili|Copia|Cancella|Cerca campo o valore|Dettagli tecnici|Risultato attuale accettato|Nuova anteprima · non applicata|Campo|Valore',
'el':'Προαιρετική διόρθωση με σημεία ελέγχου. Έλεγχος,προεπισκόπηση και αποδοχή. Χωρίς πρόσθετα φίλτρα.|Προσθήκη σημείων…|Έλεγχος σημείων|Προβολή αντιστοιχιών|Προεπισκόπηση διόρθωσης|Αποδοχή διορθωμένου χάρτη|Έγινε αποδοχή|Προβολή επιλεγμένου αποτελέσματος|Άνοιγμα φακέλου|Μέση κατακόρυφη μετατόπιση|Χωρική διόρθωση · GPR / RBF|Αναφορά και μονάδα μέτρου|Δεδομένα ελέγχου|Πληροφορίες · ορατά αποτελέσματα|Αντιγραφή|Εκκαθάριση|Αναζήτηση πεδίου ή τιμής|Τεχνικές λεπτομέρειες|Τρέχον αποδεκτό αποτέλεσμα|Νέα προεπισκόπηση · δεν εφαρμόστηκε|Πεδίο|Τιμή'
}
if not (all(len(values.split('|'))==len(KEYS) for values in CATALOGS.values())):
    raise RuntimeError('Invalid runtime stream or localization catalog')
CATALOGS={code:dict(zip(KEYS,values.split('|'))) for code,values in CATALOGS.items()}
if not (all(set(v)==set(KEYS) and all(v.values()) for v in CATALOGS.values())):
    raise RuntimeError('Invalid runtime stream or localization catalog')
def text(code,key):
    from .ui_localization import text as display_text
    eng=CATALOGS['en'][key]
    res=display_text(eng,code)
    if code!='en' and res==eng:
        return CATALOGS.get(code,{}).get(key,eng)
    return res


# Compact secondary commands;canonical English with eight translations.
_COMPACT={'en':('More','Correction methods'),'ar':('المزيد','طرق التصحيح'),'fr':('Plus','Méthodes de correction'),'sw':('Zaidi','Njia za marekebisho'),'ja':('その他','補正方法'),'zh':('更多','校正方法'),'it':('Altro','Metodi di correzione'),'el':('Περισσότερα','Μέθοδοι διόρθωσης')}
KEYS+=['more','methods']
for code,(more,methods) in _COMPACT.items():CATALOGS[code].update(more=more,methods=methods)
if not (all(set(values)==set(KEYS) for values in CATALOGS.values())):
    raise RuntimeError('Invalid runtime stream or localization catalog')

# Short confirmation captions avoid forcing the scroll page wider than its viewport.
_CONFIRM={'en':'Confirm datum & metres','ar':'تأكيد المرجع والوحدة بالمتر','fr':'Confirmer référence et mètres','sw':'Thibitisha rejea na mita','ja':'基準面とメートル単位を確認','zh':'确认基准和米单位','it':'Conferma datum e metri','el':'Αναφορά και μέτρα'}
for code,caption in _CONFIRM.items():CATALOGS[code]['confirm']=caption
