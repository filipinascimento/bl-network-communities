#!/usr/bin/env python

import sys
import os.path
from os.path import join as PJ
import json
import numpy as np
from tqdm import tqdm
import igraph as ig
import louvain
import math
import jgf.igraph
from inspect import signature


def isFloat(value):
	if(value is None):
		return False
	try:
		numericValue = float(value)
		return np.isfinite(numericValue)
	except (ValueError, TypeError):
		return False


class NumpyEncoder(json.JSONEncoder):
	def default(self, obj):
		if isinstance(obj, (np.int_, np.intc, np.intp, np.int8,
			np.int16, np.int32, np.int64, np.uint8,
			np.uint16, np.uint32, np.uint64)):
			ret = int(obj)
		elif isinstance(obj, (np.floating,)):
			ret = float(obj)
		elif isinstance(obj, (np.ndarray,)): 
			ret = obj.tolist()
		else:
			ret = json.JSONEncoder.default(self, obj)

		if isinstance(ret, (float)):
			if math.isnan(ret):
				ret = None

		if isinstance(ret, (bytes, bytearray)):
			ret = ret.decode("utf-8")

		return ret

results = {"errors": [], "warnings": [], "brainlife": [], "datatype_tags": [], "tags": []}

def warning(msg):
	global results
	results['warnings'].append(msg) 
	#results['brainlife'].append({"type": "warning", "msg": msg}) 
	print(msg)

def error(msg):
	global results
	results['errors'].append(msg) 
	#results['brainlife'].append({"type": "error", "msg": msg}) 
	print(msg)

def exitApp():
	global results
	with open("product.json", "w") as fp:
		json.dump(results, fp, cls=NumpyEncoder)
	if len(results["errors"]) > 0:
		sys.exit(1)
	else:
		sys.exit()

def exitAppWithError(msg):
	global results
	results['errors'].append(msg) 
	#results['brainlife'].append({"type": "error", "msg": msg}) 
	print(msg)
	exitApp()





def louvain_find_partition_multiplex(graphs, partition_type,layer_weights=None, seed=None, **kwargs):
	""" Detect communities for multiplex graphs.
	Each graph should be defined on the same set of vertices, only the edges may
	differ for different graphs. See
	:func:`Optimiser.optimise_partition_multiplex` for a more detailed
	explanation.
	Parameters
	----------
	graphs : list of :class:`ig.Graph`
		List of :class:`louvain.VertexPartition` layers to optimise.
	partition_type : type of :class:`MutableVertexPartition`
		The type of partition to use for optimisation (identical for all graphs).
	seed : int
		Seed for the random number generator. By default uses a random seed
		if nothing is specified.
	**kwargs
		Remaining keyword arguments, passed on to constructor of ``partition_type``.
	Returns
	-------
	list of int
		membership of nodes.
	float
		Improvement in quality of combined partitions, see
		:func:`Optimiser.optimise_partition_multiplex`.
	Notes
	-----
	We don't return a partition in this case because a partition is always
	defined on a single graph. We therefore simply return the membership (which
	is the same for all layers).
	See Also
	--------
	:func:`Optimiser.optimise_partition_multiplex`
	:func:`slices_to_layers`
	Examples
	--------
	>>> n = 100
	>>> G_1 = ig.Graph.Lattice([n], 1)
	>>> G_2 = ig.Graph.Lattice([n], 1)
	>>> membership, improvement = louvain.find_partition_multiplex([G_1, G_2],
	...                                                            louvain.ModularityVertexPartition)
	"""
	n_layers = len(graphs)
	partitions = []
	if(layer_weights is None):
		layer_weights = [1]*n_layers
	for graph in graphs:
		partitions.append(partition_type(graph, **kwargs))
	optimiser = louvain.Optimiser()

	if (not seed is None):
		optimiser.set_rng_seed(seed)

	improvement = optimiser.optimise_partition_multiplex(partitions, layer_weights)
	return partitions[0].membership, improvement



def SBMMinimizeMembership(graphs, layerWeights=None, weightMode="real-normal"):
	try:
		import graph_tool.all as gt
	except ImportError:
		exitAppWithError("The sbm method requires graph-tool.")

	layered = len(graphs) > 1
	graph = graphs[0]
	g = gt.Graph(directed=graph.is_directed())
	g.add_vertex(graph.vcount())

	weighted = "weight" in graph.edge_attributes()
	weightsProperty = g.new_edge_property("double") if weighted else None
	layerProperty = g.new_edge_property("int32_t") if layered else None

	for graphIndex, graph in enumerate(graphs):
		weightMultiplier = layerWeights[graphIndex] if layered and layerWeights is not None else 1
		for edge in graph.es:
			gedge = g.add_edge(edge.source, edge.target)
			if weighted:
				weightsProperty[gedge] = weightMultiplier * edge["weight"]
			if layered:
				layerProperty[gedge] = graphIndex

	state_args = {"deg_corr": True}
	if weighted:
		state_args["recs"] = [weightsProperty]
		state_args["rec_types"] = [weightMode]
	if layered:
		state_args["ec"] = layerProperty

	minimize = gt.minimize_blockmodel_dl
	if "state" in signature(minimize).parameters:
		state_type = gt.LayeredBlockState if layered else gt.BlockState
		if layered:
			state_args["independent"] = True
		state = minimize(g, state=state_type, state_args=state_args)
	else:
		# Compatibility with the graph-tool API used by the registered container.
		del state_args["deg_corr"]
		if layered:
			state_args["layers"] = True
		state = minimize(g, deg_corr=True, layers=layered, state_args=state_args)
	return list(state.get_blocks())



configFilename = "config.json"
argCount = len(sys.argv)
if(argCount > 1):
		configFilename = sys.argv[1]

outputDirectory = "output"
outputFile = PJ(outputDirectory,"network.json.gz")

if(not os.path.exists(outputDirectory)):
		os.makedirs(outputDirectory)

with open(configFilename, "r") as fd:
		config = json.load(fd)


communiMethod = "louvain"
infomap_trials = 10
louvain_resolution = 1.0
louvain_quality_function = "modularity"
assymetricNegativeWeights = True

if("method" in config):
	communiMethod = config["method"].lower()

if("louvain-quality-function" in config and config["louvain-quality-function"]):
	louvain_quality_function = config["louvain-quality-function"].lower()

if("louvain-resolution" in config and isFloat(config["louvain-resolution"])):
	louvain_resolution = float(config["louvain-resolution"])

if("infomap-trials" in config and config["infomap-trials"]):
	infomap_trials = int(config["infomap-trials"])

if("assymetric-negative" in config):
	assymetricNegativeWeights = config["assymetric-negative"]

networks = jgf.igraph.load(config["network"], compressed=True)
if not networks:
	exitAppWithError("No network found in data.")

outputNetworks = []

for network in tqdm(networks):
	weighted = "weight" in network.edge_attributes()
	if weighted:
		# Some JGF producers omit equivalent unit weights, but a present weight
		# column must have a finite value for every edge.
		try:
			edge_weights = np.asarray(network.es["weight"], dtype=float)
		except (ValueError, TypeError):
			exitAppWithError("Edge weights must be finite numbers.")
		if not np.isfinite(edge_weights).all():
			exitAppWithError("Edge weights must be finite numbers.")
		network.es["weight"] = edge_weights.tolist()
	signed = weighted and np.any(edge_weights < 0)
	has_layers = "layer" in network.edge_attributes() and network.ecount() > 0
	layered = False
	if communiMethod == "louvain" and signed:
		if has_layers:
			exitAppWithError("Signed networks with explicit layers require the sbm method.")
		network_pos = network.subgraph_edges(network.es.select(weight_gt=0), delete_vertices=False)
		network_neg = network.subgraph_edges(network.es.select(weight_lt=0), delete_vertices=False)
		network_neg.es["weight"] = [-w for w in network_neg.es["weight"]]
		layerNetworks = [network_pos, network_neg]
		layerWeights = [1, -1]
		layered = True
	elif has_layers and communiMethod in ("louvain", "sbm"):
		provided = network["edge-layer-weights"] if "edge-layer-weights" in network.attributes() else {}
		layerNames = list(dict.fromkeys(network.es["layer"]))
		layerWeights = [provided.get(name, provided.get(str(name), 1)) for name in layerNames]
		layerNetworks = [
			network.subgraph_edges(network.es.select(layer_eq=name), delete_vertices=False)
			for name in layerNames
		]
		layered = True

	if(communiMethod=="louvain"):
# 			optimiser = louvain.Optimiser()
# 				diff = optimiser.optimise_partition_multiplex(
# [part_pos, part_neg]
		hasResolution = False
		if(layered):
			modularityWeights = layerWeights
		partitionFunction = louvain.ModularityVertexPartition
		if(louvain_quality_function=="modularity"):
			partitionFunction = louvain.ModularityVertexPartition
			if(signed and assymetricNegativeWeights):
				layerSizes = [g.ecount() for g in layerNetworks]
				allCount = np.sum(layerSizes)
				modularityWeights = [layerWeights[layerIndex]*layerSizes[layerIndex]/allCount for layerIndex in range(len(layerWeights))]
				modularityWeights[0] = 1.0
		elif(louvain_quality_function=="rbconfiguration"):
			partitionFunction = louvain.RBConfigurationVertexPartition
			hasResolution = True
			if(signed and assymetricNegativeWeights):
				layerSizes = [g.ecount() for g in layerNetworks]
				allCount = np.sum(layerSizes)
				modularityWeights = [layerWeights[layerIndex]/allCount for layerIndex in range(len(layerWeights))]
				modularityWeights[0] = 1.0/layerWeights[0]
		elif(louvain_quality_function=="rber"):
			partitionFunction = louvain.RBERVertexPartition
			hasResolution = True
			if(signed and assymetricNegativeWeights):
				layerSizes = [g.ecount() for g in layerNetworks]
				allCount = np.sum(layerSizes)
				modularityWeights = [layerWeights[layerIndex]/allCount for layerIndex in range(len(layerWeights))]
				modularityWeights[0] = 1.0/layerWeights[0]
		elif(louvain_quality_function=="cpm"):
			partitionFunction = louvain.CPMVertexPartition
			hasResolution = True
			if(signed and assymetricNegativeWeights):
				layerSizes = [g.ecount() for g in layerNetworks]
				allCount = np.sum(layerSizes)
				modularityWeights = [layerWeights[layerIndex]/allCount for layerIndex in range(len(layerWeights))]
				modularityWeights[0] = 1.0/layerWeights[0]
		elif(louvain_quality_function=="significance"):
			partitionFunction = louvain.SignificanceVertexPartition
			hasResolution = False
			if(weighted):
				exitAppWithError("Significance quality does not work for weighted networks")
		elif(louvain_quality_function=="surprise"):
			partitionFunction = louvain.SurpriseVertexPartition
			hasResolution = False
			if(signed and assymetricNegativeWeights):
				layerSizes = [g.ecount() for g in layerNetworks]
				allCount = np.sum(layerSizes)
				modularityWeights = [layerWeights[layerIndex]/allCount for layerIndex in range(len(layerWeights))]
				modularityWeights[0] = 1.0/layerWeights[0]
		else:
			exitAppWithError("Invalid louvain method.")
		
		kwargs = {}
		if weighted:
			kwargs["weights"] = "weight"
		if hasResolution:
			kwargs["resolution_parameter"] = louvain_resolution
		if layered:
			membership, _ = louvain_find_partition_multiplex(
				layerNetworks, partitionFunction, layer_weights=modularityWeights, **kwargs)
		else:
			membership = louvain.find_partition(network, partitionFunction, **kwargs).membership

	elif(communiMethod=="infomap"):
		if signed:
			exitAppWithError("Infomap does not work for negative weights.")
		if has_layers:
			exitAppWithError("Infomap does not use explicit layers. Select louvain or sbm.")
		membership = network.community_infomap(
			edge_weights="weight" if weighted else None, trials=infomap_trials).membership

	elif(communiMethod=="sbm"):
		if(layered):
			membership = SBMMinimizeMembership(layerNetworks,layerWeights = layerWeights)
		else:
			membership = SBMMinimizeMembership([network])
	else:
		exitAppWithError("Invalid community detection method (%s)."%communiMethod)

	network.vs["Community"] = membership
	
	outputNetworks.append(network)

jgf.igraph.save(outputNetworks, outputFile, compressed=True)

exitApp()