import re
import argparse
from openai import OpenAI
from dotenv import load_dotenv
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from bs4 import BeautifulSoup, NavigableString, Tag
import plotly
import plotly.graph_objects as go
import plotly.io as pio
import json

def parse_table(table):
    """
    Parses a single HTML table element into a Python object with the following structure:
    
    {
      'title': '',      # From the <caption> tag, if present.
      'data': [         # A list of dictionaries representing table rows.
        {
          'col1': data1,
          'col2': data2,
          ...
        },
        ...
      ]
    }
    
    If a header cell is of the form "Sweetfern Rust (#, %)", it will split the header into two:
    "Sweetfern Rust (#)" and "Sweetfern Rust (%)", and it will expect corresponding cell values
    to be in the format "18 (33%)".
    
    Args:
        table (bs4.element.Tag): A BeautifulSoup element corresponding to a <table>.
        
    Returns:
        dict: The table data structured as described.
    """
    # Get table title from <caption> if available.
    caption_tag = table.find('caption')
    title = caption_tag.get_text(strip=True) if caption_tag else ''

    # Process header row: assume the first <tr> containing <th> elements is the header row.
    header_row = table.find('tr')
    if not header_row:
        return None

    processed_headers = []  # List to store final header names.
    split_info = []         # List to record number of subcolumns for each header cell.
    
    # Regex pattern to detect headers like: "BaseName (sub1, sub2)"
    header_split_pattern = re.compile(r"^(.*?)\(([^()]+)\)$")
    
    header_cells = header_row.find_all('th')
    for header in header_cells:
        header_text = header.get_text(strip=True)
        match = header_split_pattern.match(header_text)
        if match and ',' in match.group(2):
            base = match.group(1).strip()
            parts = [p.strip() for p in match.group(2).split(',')]
            # Create new header names for each subcolumn.
            new_headers = [f"{base} ({part})" for part in parts]
            processed_headers.extend(new_headers)
            split_info.append(len(new_headers))
        else:
            processed_headers.append(header_text)
            split_info.append(1)

    data = []
    # Get all rows skipping the header row.
    rows = table.find_all('tr')[1:]
    
    # Regex pattern to extract cell values from a format like "18 (33%)"
    cell_value_pattern = re.compile(r"^(.*?)\s*\((.*?)\)$")
    
    for row in rows:
        cells = row.find_all('td')
        if not cells:
            continue

        row_dict = {}
        header_index = 0  # To track position within processed_headers.
        for i, cell in enumerate(cells):
            cell_text = cell.get_text(strip=True)
            # Determine number of subcolumns expected for this header cell.
            num_subcols = split_info[i] if i < len(split_info) else 1
            
            if num_subcols == 1:
                # For a standard column, simply map header to cell text.
                row_dict[processed_headers[header_index]] = cell_text
                header_index += 1
            else:
                # For headers with multiple subcolumns, expect cell text like "18 (33%)"
                match_cell = cell_value_pattern.match(cell_text)
                if match_cell:
                    # Extract parts before and inside the parentheses.
                    values = [match_cell.group(1).strip(), match_cell.group(2).strip()]
                else:
                    # Fallback: assign full text to the first subcolumn and empty strings to others.
                    values = [cell_text] + [''] * (num_subcols - 1)
                # If the cell text is '-' or empty, replace all subcolumns with '0'.
                if cell_text == '-' or cell_text == '':
                    values = ['0'] * num_subcols
                # Map each subcolumn header to its corresponding value.
                for j in range(num_subcols):
                    key = processed_headers[header_index + j]
                    row_dict[key] = values[j] if j < len(values) else '0'
                header_index += num_subcols

        data.append(row_dict)
    
    return {
        'title': title,
        'data': data
    }


def get_available_plots(client, table, prvText, nextText):
    
    messages = [
        {
        "role": "user",
        "content": [
            {
            "type": "text",
            #"text":  f"You will be given a table from a book. Your task is to take this table and try to make visualization that reflects what the authors want to say the table. Give me three visualizations. Give three sentences of the title of the visualization each separated by a new line. You can use different kinds of graph/charts/etc. if needed but it must be supported by plotly. Include chart type name in the generated visualization text, for example 'Pie chart showing ...'. ALso try to use all the data types.  Output nothing else. Data: {json.dumps(table)}"
            "text":  f"You will be given some text from a book. The text will contain some text, a table and more text. Your task is to take this text and table and try to make visualization that reflects what the authors want to say about the table. Give me three visualizations, give me three sentences of the title of the visualization each separated by a new line. You can use different kinds of graph/charts/etc. if needed but it must be supported by plotly. Include chart type name in the generated visualization text, for example 'Pie chart showing ...'. ALso try to use all the data types.  Output nothing else. Data: {prvText}\n\n{json.dumps(table)}\n\n{nextText}"
            },
        ],
        }
        ]
    
    response = client.chat.completions.create(
        model="gpt-4o",
        messages=messages
    )

    lines = response.choices[0].message.content.split("\n")

    # Remove empty strings or strings that are only whitespace
    filtered_lines = [line for line in lines if line.strip()]

    return filtered_lines

def get_table_plotly_func(client, table, visualizations):
    vis = []
    for visualization in visualizations:
        try:
            messages = [
                {
                "role": "user",
                "content": [
                    {
                    "type": "text",
                    "text":  f"Your job is to get me a python function named generateVisualization. Try to include as much detail as possible. The function will take in data with the following format {json.dumps(table)}. The function should take in the data, make a plotly visualization on the title {visualization} and output the plotly object. Input data object will be normal python object. Also convert each data type to appropriate type like number if requried. Donot output anything other than the python code."
                    },
                ],
                },
                ]
        
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=messages
            )

            code = (response.choices[0].message.content).replace("```python","").replace("```","")
            exec(code, globals())


            fig = generateVisualization(table)
            vis.append(plotly.offline.plot(fig, include_plotlyjs=False, output_type='div'))
        except Exception:
            continue

    return vis


def parseDataAndGenerateVisualization(beforeText, tableText, afterText):
    load_dotenv()
    client = OpenAI()

    soup = BeautifulSoup("<html><body>"+tableText+"</body></html>", 'html.parser')
    table = soup.find_all('table')
    table_obj = parse_table(table[0])
    if table_obj:
        # Get visualization topics and the corresponding Plotly visualizations.
        visTopics = get_available_plots(client, table_obj, beforeText, afterText)
        visualizations = get_table_plotly_func(client, table_obj, visTopics)

    return visualizations


class VisualizationAPIView(APIView):
    """API endpoint that generates Plotly visualizations for a provided HTML table and surrounding text."""
    def post(self, request):
        before_text = request.data.get('beforeText', '')
        table_text = request.data.get('tableText', '')
        after_text = request.data.get('afterText', '')

        if not table_text:
            return Response({"error": "tableText is required."}, status=status.HTTP_400_BAD_REQUEST)


        visualizations = parseDataAndGenerateVisualization(before_text, table_text, after_text)

        return Response({
            "visualizations": visualizations,
        }, status=status.HTTP_200_OK)
