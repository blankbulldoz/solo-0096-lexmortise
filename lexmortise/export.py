import csv
import io

from .lookup import Lookup


def projection_csv(bundle, language):
    reader = Lookup(bundle, language)
    output = io.StringIO(newline='')
    writer = csv.writer(output, lineterminator='\r\n')
    writer.writerow(('key', 'terminal', 'requested_language', 'actual_language', 'text'))
    for entry in bundle.entries:
        hit = reader.get(entry.key)
        writer.writerow((entry.key, hit['terminal'], language, hit['language'], hit['text']))
    return output.getvalue().encode('utf-8')
