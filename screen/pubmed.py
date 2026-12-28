"""PubMed metadata for a list of PMIDs (E-utilities, free, no key): title, abstract, journal, year,
publication types, DOI, PMC id and the ClinicalTrials.gov numbers the record carries (DataBankList).
Also resolves a DOI to a PMID (esearch) for PDFs whose file name carries no PMID.
"""
import re, time
import requests
from lxml import etree

EFETCH = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/efetch.fcgi'
ESEARCH = 'https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi'
UA = {'User-Agent': 'trial-paper-screen/0.1 (research)'}
NCT = re.compile(r'NCT\d{8}')


def fetch(pmids, sleep=0.4):
    out = {}
    pmids = [str(p) for p in pmids]
    for i in range(0, len(pmids), 200):
        chunk = pmids[i:i + 200]
        r = None
        for attempt in range(4):
            try:
                r = requests.post(EFETCH, data={'db': 'pubmed', 'id': ','.join(chunk), 'retmode': 'xml'}, headers=UA, timeout=120)
                if r.status_code == 200 and r.content.lstrip().startswith(b'<'):
                    break
            except requests.RequestException:
                r = None
            time.sleep(3 * (attempt + 1))
        else:
            print('  pubmed chunk failed', i, flush=True)
            continue
        root = etree.fromstring(r.content)
        for art in root.iter('PubmedArticle'):
            pmid = art.findtext('.//MedlineCitation/PMID')
            a = art.find('.//Article')
            if not pmid or a is None:
                continue
            abst = ' '.join(((x.get('Label') + ': ') if x.get('Label') else '') + ' '.join(x.itertext()) for x in a.findall('.//Abstract/AbstractText'))
            ids = {x.get('IdType'): x.text for x in art.findall('.//PubmedData/ArticleIdList/ArticleId')}
            ncts = sorted({m.group(0) for x in art.findall('.//DataBankList/DataBank/AccessionNumberList/AccessionNumber') for m in [NCT.search(x.text or '')] if m})
            ncts += [n for n in NCT.findall(abst) if n not in ncts]
            authors = [' '.join(filter(None, [au.findtext('ForeName'), au.findtext('LastName')])) for au in a.findall('.//AuthorList/Author')]
            out[pmid] = {'title': ' '.join(a.find('ArticleTitle').itertext()) if a.find('ArticleTitle') is not None else '', 'abstract': ' '.join(abst.split()),
                         'journal': a.findtext('.//Journal/ISOAbbreviation') or a.findtext('.//Journal/Title'),
                         'year': a.findtext('.//JournalIssue/PubDate/Year') or (a.findtext('.//JournalIssue/PubDate/MedlineDate') or '')[:4],
                         'pub_types': [x.text for x in a.findall('.//PublicationTypeList/PublicationType')], 'doi': ids.get('doi'), 'pmcid': ids.get('pmc'),
                         'ncts': ncts, 'authors': authors}
        time.sleep(sleep)
    return out


def pmid_for_doi(doi):
    for attempt in range(3):
        try:
            time.sleep(0.4 * (attempt + 1))
            r = requests.get(ESEARCH, params={'db': 'pubmed', 'term': f'{doi}[doi]', 'retmode': 'json'}, headers=UA, timeout=60)
            ids = r.json().get('esearchresult', {}).get('idlist', [])
            return ids[0] if len(ids) == 1 else None
        except Exception:
            continue
    return None
