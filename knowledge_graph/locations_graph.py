import networkx as nx

from shared.file_manager import read_json

CONTAINS = "містить"          # a district contains a micro-district


class LocationGraph():

    def __init__(self, settings):
        self.settings = settings.knowledge_graph
        self.graph = nx.Graph()
        self.add_edges()


    def add_edges(self):
        districts = read_json(self.settings.districts_file)
        for district, micro_districts in districts.items():
            for micro in micro_districts:
                self.graph.add_edge(district, micro, kind=CONTAINS)

    def expand(self, names: list[str]) -> list[str]:
        result = []
        for name in names:
            if name not in result:
                result.append(name)
            if name in self.graph:
                for other in self.graph[name]:
                    if other not in result:
                        result.append(other)
        return result
