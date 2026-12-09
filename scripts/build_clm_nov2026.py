"""Add CLM 21/11/2026 to legacy Pages runtime without altering frozen R26."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import re
import unicodedata
from build_exam_data import ROOT, norm, fingerprint, parse_page

DATA = ROOT / 'public' / 'data' / 'exams'
CURRENT = DATA / 'current'
SOURCE = ROOT / 'data-src' / 'cap-exams' / 'supplements' / '2026-11-21-mercancias-global.json'
EID = '2026-11-21-mercancias-global'
LETTERS = 'ABCD'


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')), encoding='utf-8')


def count_unique(rows):
    ids, texts = set(), set()
    for row in rows:
        identity = row['canonicalQuestionId'] or row['id']
        question = unicodedata.normalize('NFKC', row['question']).lower()
        question = re.sub(r'[¿?¡!.,;:()\[\]{}]', '', re.sub(r'\s+', ' ', question)).strip()
        if identity not in ids and question not in texts:
            ids.add(identity)
            texts.add(question)
    return len(ids)


def main():
    source = read(SOURCE)
    key = source['correctAnswers']
    assert source['id'] == EID and len(key) == 100 and set(key) <= set(LETTERS)
    assert sha256(key.encode()).hexdigest() == source['keyDigestSha256']
    assert source['reserveAnswers'] == {'101':'C','102':'C','103':'A'}
    assert source['rectification']['annulled'] == 100 and source['rectification']['replacedBy'] == 102
    rows = []
    for page in source['pages']:
        parsed, bad = parse_page(page['text'], page['page'])
        assert not bad, bad
        rows.extend(parsed)
    assert [r['number'] for r in rows] == list(range(1,104))
    assert all(set(r['options']) == set(LETTERS) and all(r['options'].values()) for r in rows)
    # Position 100 in the effective simulation is original reserve 102.
    # All 103 original items and all original keys remain in SOURCE.
    chosen = rows[:99] + [rows[101]]
    bank, by_statement = defaultdict(list), defaultdict(list)
    for path in (ROOT / 'public' / 'data' / 'questions').glob('*.json'):
        for q in read(path):
            bank[fingerprint(q)].append(q)
            by_statement[norm(q['question'])].append(q)
    assert sum(map(len, bank.values())) == 8655
    new_rows, flags, conflicts = [], [], []
    for slot, q in enumerate(chosen, 1):
        printed_number = q['number']
        official = key[printed_number-1] if printed_number <= 100 else source['reserveAnswers'][str(printed_number)]
        matches = bank.get(fingerprint(q), [])
        method = 'pregunta_y_cuatro_opciones_exactas' if matches else 'sin_coincidencia'
        if not matches:
            candidates = by_statement.get(norm(q['question']), [])
            possible = []
            for candidate in candidates:
                correct_text = norm(candidate['options'][candidate['correctAnswer']])
                mapped = [k for k,v in q['options'].items() if norm(v)==correct_text]
                if len(mapped) != 1:
                    possible = []
                    break
                possible.append(mapped[0])
            if possible and len(set(possible))==1:
                matches = candidates
                method = 'enunciado_y_texto_respuesta_exactos'
        mapped = set()
        for b in matches:
            wanted = norm(b['options'][b['correctAnswer']])
            mapped.update(k for k,v in q['options'].items() if norm(v)==wanted)
        inferred = next(iter(mapped)) if len(mapped)==1 else None
        original = matches[0] if matches and inferred else None
        dispute = len(mapped)>1 or (inferred is not None and inferred!=official)
        group_hash = sha256(fingerprint(q).encode()).hexdigest()
        status = 'conflicto_pdf_original_banco_pendiente_cotejo_enunciado' if dispute else 'plantilla_pdf_oficial_verificada'
        row = dict(q,number=slot,sourceQuestionNumber=printed_number,examId=EID,date=source['date'],category='mercancias',model='GLOBAL',
            id=original['id'] if original else 'cap-'+group_hash[:24],
            canonicalQuestionId=original['id'] if original else None,canonicalCode=original['code'] if original else None,
            section=original['section'] if original else 'CAP-mercancias',code=original['code'] if original else 'CAP-'+EID+'-'+str(printed_number),
            norm=original.get('norm','') if original else '',reference=original.get('reference','') if original else '',
            questionnaireId=original['questionnaireId'] if original else 'examenes-cap',
            correctAnswer=None if dispute else official,bankAnswer=inferred,templateAnswer=official,
            originalSheetAnswer=official,originalSheetQuestionNumber=printed_number,originalSheetSourceFile=source['templateFile'],
            originalSheetSha256=source['templateSha256'],mappedSheetAnswer=official,mappedSheetQuestionNumber=printed_number,
            answerDispute={'bankAnswer':inferred,'pdfAnswer':official,'reason':'Discrepancia con el banco general; se conserva la respuesta impresa y no se puntúa hasta revisar.'} if dispute else None,
            scoringEligible=not dispute,rawTemplateAnswer=official,templateNumberUsed=printed_number,
            templateAlignmentStatus='reserva_102_sustituye_100' if slot==100 else 'sin_ajuste',
            templateVisualCorrectionStatus='plantilla_pdf_original_verificada',
            answerStatus=status,matchMethod=method,sourcePage=q['page'],
            frequencyGroup='b:'+original['code'] if original else 't:'+group_hash[:18],
            reviewRequired=dispute,answerEditoriallyVerified=False,answerEditorialEvidence='',
            answerEvidenceUrl=source['rectification']['url'] if slot==100 else source['templateUrl'],
            answerEvidenceSource='Junta de Comunidades de Castilla-La Mancha',
            answerTemplateOfficiallyVerified=True,answerTemplateSourceAuthority='Plantilla aprobada por el tribunal el 23/11/2026',
            printedSheetLabel=printed_number,answerTemplateSourceSha256=source['templateSha256'],
            sourceUrl=source['sourceUrl'],sourceMethod='TEXTO_PDF_Y_LECTURA_VISUAL_PLANTILLA')
        fs=[]
        if dispute:
            conflicts.append({'number':slot,'sourceQuestionNumber':printed_number,'bank':inferred,'printed':official,'mappedCandidates':sorted(mapped)})
            fs.append({'code':'conflicto_clave_bloqueada','priority':'P0','description':'Diferencia entre plantilla y banco; no puntúa','evidence':source['templateUrl'],'sourceStatus':status})
        if slot==100:
            fs.append({'code':'reserva_oficial_102','priority':'P1','description':'Pregunta original 100 anulada y sustituida por la reserva 102; acuerdo de 04/12/2026','evidence':source['rectification']['url'],'sourceStatus':'rectificacion_publicada'})
        if inferred is None and not dispute:
            fs.append({'code':'sin_segundo_cotejo_banco','priority':'P2','description':'Respuesta de la plantilla oficial sin segunda coincidencia en banco','evidence':source['templateUrl'],'sourceStatus':status})
        flags.append({'number':slot,'sourcePage':q['page'],'priority':min([x['priority'] for x in fs],default='P4'),'flags':fs,'textReviewRequired':False,'editoriallyReviewed':False})
        new_rows.append(row)
    assert new_rows[-1]['sourceQuestionNumber']==102 and new_rows[-1]['originalSheetAnswer']=='C'
    assert all(r['originalSheetAnswer']==key[i] for i,r in enumerate(new_rows[:99]))
    index = read(DATA/'index.json')
    assert index['totalExamModels']==26 and index['totalImportedQuestions']==2600
    assert index['mercanciasTemplateStats']['scorableAppearances']==2397
    legacy = {meta['id']:read(ROOT/'public'/meta['path']) for meta in index['exams']}
    assert EID not in legacy
    ready = sum(r['scoringEligible'] for r in new_rows)
    meta = dict(id=EID,date=source['date'],category='mercancias',model='GLOBAL',sourcePageStart=2,sourcePageEnd=19,
        sourcePdf=source['sourcePdf'],templateFile=source['templateFile'],sourceUrl=source['sourceUrl'],
        templateUrl=source['templateUrl'],rectification=source['rectification'],originalSheetAnswersCount=100,
        disputedCount=len(conflicts),scoringEligibleCount=ready,hasOriginalAnswerSheet=True,count=100,expectedCount=100,readyCount=ready,
        status='practicable_pendiente_auditoria' if ready==100 else 'parcial_en_revision')
    index['exams'].append(meta)
    # Preserve the frozen order for unique-question counting.
    data = {**legacy,EID:new_rows}
    all_rows = [r for m in index['exams'] for r in data[m['id']]]
    denominations = Counter(m['category'] for m in index['exams'] if data[m['id']])
    appears = defaultdict(set)
    for r in all_rows:
        appears[(r['category'],r['frequencyGroup'])].add(r['examId'])
    freq = {}
    for m in index['exams']:
        m['path']='data/exams/current/questions/'+m['id']+'.json'
        for r in data[m['id']]:
            r['examFrequency']=len(appears[(r['category'],r['frequencyGroup'])])
            r['examFrequencyDenominator']=denominations[r['category']]
            if r['canonicalQuestionId'] and r['category']=='mercancias':
                freq[r['canonicalQuestionId']]={'count':r['examFrequency'],'denominator':r['examFrequencyDenominator'],'category':r['category']}
        write(CURRENT/'questions'/f"{m['id']}.json",data[m['id']])
    eligible_ids={m['id'] for m in index['exams'] if m['category']=='mercancias' and m['hasOriginalAnswerSheet']}
    history=[r for r in all_rows if r['examId'] in eligible_ids]
    graded=[r for r in history if r['scoringEligible']]
    index.update(version='2026-12-09-pages-clm',totalExamModels=len(index['exams']),totalImportedQuestions=len(all_rows),categoryCounts=dict(denominations),
        mercanciasTemplateStats={'templateExamModels':len(eligible_ids),'originalAppearances':len(history),'uniqueQuestions':count_unique(history),'scorableAppearances':len(graded),'uniqueScorableQuestions':count_unique(graded)},
        answerStatuses=dict(Counter(r['answerStatus'] for r in all_rows)))
    assert len(all_rows)==2700 and len(eligible_ids)==25 and len(history)==2500 and len(graded)==2397+ready
    for eid, updated in legacy.items():
        frozen=read(DATA/'questions'/f'{eid}.json')
        assert len(frozen)==len(updated)
        for old,new in zip(frozen,updated):
            assert {k:v for k,v in old.items() if k not in ('examFrequency','examFrequencyDenominator')} == {k:v for k,v in new.items() if k not in ('examFrequency','examFrequencyDenominator')}
    write(CURRENT/'index.json',index)
    write(CURRENT/'frequency_by_bank.json',freq)
    triage=read(DATA/'editorial_triage_r21.json')
    assert triage['totalExams']==26 and triage['totalQuestions']==2600
    triage['questions'][EID]=flags
    triage['exams'].append(dict(examId=EID,date=source['date'],category='mercancias',model='GLOBAL',questionCount=100,
        **{f'P{i}':sum(x['priority']==f'P{i}' for x in flags) for i in range(5)},pendingVisualTranscription=0,
        withoutBankCorroboration=sum(x['priority']=='P2' for x in flags),manualReviewCompletedCount=0))
    triage.update(totalExams=27,totalQuestions=2700,printedAnswers=2500,scoredBeforeAfter=2508+ready)
    counts=Counter(triage['flagCounts'])
    for item in flags:
        counts[item['priority']]+=1
        counts.update(f['code'] for f in item['flags'])
    triage['flagCounts']=dict(counts)
    write(CURRENT/'editorial_triage.json',triage)
    write(CURRENT/'nov2026_provenance.json',{k:v for k,v in source.items() if k!='pages'} | {
        'originalAnnulledQuestion':rows[99],'reserveQuestions':rows[100:],
        'effectiveSourceNumbers':[r['sourceQuestionNumber'] for r in new_rows],
        'readyCount':ready,'bankConflicts':conflicts})
    print('PASS CLM NOV2026:',json.dumps({'models':27,'positions':2700,'ready':ready,'conflicts':conflicts,'effectiveLast':102,'legacyUnchangedExceptFrequency':True},ensure_ascii=False))


if __name__=='__main__':
    main()
