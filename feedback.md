create a project that has this cycle:

a ollama docker as shown in the example provided using gpt oss 120b

a middleware backend in any technology you think is best for this (can be nextjs nodejs, python, even c# or whatever your think is best for this scenario)

a frontend for interacting with the system (if you opt for nextjs then all would be in the same, but this will depend on your analysis of what is best)

the goal:

an AI tool that does the next:
the use come with a text like "create me a contract for escrow games, i want a multiplayer tic tac toe so players can create a game room, play 1vs1 paying an entry fee, and the winner gets the pool"
this should do the next:
1- agent instance first generates the solidity code of the contract.
2- agent reviewer reviews the quality, check if there are issues like basic, not making too heavy ocntracts, having clear functions inside the contract, followiung good practices etc, and propose changes to the first agent.
3- agent validator, it simply compiles it and check it work, if does not work, provide the error and issues to first agent again.

put a max of iterations, if never gets validated then should fail.
the first agent, not sure if solidity has test, but the agent if solidity supports, should also make test.
once all is reviewed and validated, the tool should compile the contract, and deploy it.

this is the tricky part, FIND A WAY is extremely easy and plug and play this part, which is the key of all:
- how can we make the sign of the contract to be deployed? which are the easiest ways?
- one method could be simply trigger the wallet inside the browser plug in to sign it, but how do we abstract it? or allow user to also do this "standalone" without the need of the UI? is why preferred i would like frontend divorced from backend.

ALWAYS provide an openAPI documented of the whole process, this is a repo so the readme.MD must be perfect, and this is to show my capacity, PRIORITIZE SHIPPING AND WORKING THAN ANYTHING ELSE, so if we can not divorse frontend from backend because is "too problematic" then fit all together i dont mind.

this is for selling myself, so make the readme.md excellent deeply compact and beautiful.
Extra big effort, if you can create an llm.txt and allow this tool to be open source so any other agent reads the llm.txt and use the tool even better.