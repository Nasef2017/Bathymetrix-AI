"""Offline bibliography shared by Docs, citations and BibTeX export."""
import json,re
from pathlib import Path

DOCS_ROOT=Path(__file__).resolve().parents[1]/'docs'

def references():
    return json.loads((DOCS_ROOT/'references.json').read_text(encoding='utf-8'))

def citation(record):
    text=record['author'].replace(' and others','; et al.').replace(' and ','; ')+f" ({record.get('year') or 'n.d.'}). {record['title']}."
    if record.get('journal'):
        text+=' '+record['journal']
        if record.get('volume'):text+=', '+record['volume']
        if record.get('number'):text+='('+record['number']+')'
        if record.get('pages'):text+=', '+record['pages']
        text+='.'
    elif record.get('booktitle'):
        text+=' '+record['booktitle']+((', '+record['volume']) if record.get('volume') else '')+'.'
    elif record.get('publisher'):text+=' '+record['publisher']+'.'
    return text+' '+record['url']

def short_label(record):
    author=record['author'].split(' and ')[0].split(',')[0]
    if ' and ' in record['author']:author+=' et al.'
    return author+' ('+(record.get('year') or 'n.d.')+')'

def bibtex(records):
    def escape(value):
        return str(value).replace('\\',r'\textbackslash{}').replace('{',r'\{').replace('}',r'\}').replace('&',r'\&').replace('%',r'\%')
    blocks=[]
    for record in records:
        fields={key:record.get(key) for key in ('author','title','year','journal','booktitle','publisher','volume','number','pages','doi','url')}
        fields['urldate']='2026-12-09'
        fields['note']=record['used_in']
        blocks.append('@'+record.get('entry_type',('article' if record.get('journal') else 'misc'))+'{'+record['id']+',\n'+',\n'.join('  '+key+' = {'+escape(value)+'}' for key,value in fields.items() if value)+'\n}')
    return '\n\n'.join(blocks)+'\n'

def references_markdown(records=None):
    records=references() if records is None else records
    parts=['# Key References','Cite the software, methods and data you used. Record software and dataset versions, the data subset and access date.','See [How to Cite](How_to_Cite.md) and [workflow differences](Protocol_Differences.md).']
    category=None
    for record in records:
        if category!=record['category']:
            category=record['category'];parts.append('## '+category)
        parts.extend(['### '+short_label(record),citation(record),'**Used in:** '+record['used_in']])
    return '\n\n'.join(parts)+'\n'
